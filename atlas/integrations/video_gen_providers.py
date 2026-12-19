"""Video generation providers (`GenerateVideo`): Google Gemini Veo (`predictLongRunning`) and
OpenAI Videos (`/v1/videos`). Each polls until the MP4 bytes are ready and never leaks API keys
in logs or errors."""

import asyncio
import base64
import binascii
import logging
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx2

from atlas import provider_keys

logger = logging.getLogger(__name__)

type VideoAspectRatio = Literal["16:9", "9:16", "1:1"]
type VideoProviderId = Literal["gemini", "openai"]

ASPECT_RATIOS: tuple[VideoAspectRatio, ...] = ("16:9", "9:16", "1:1")
MIN_DURATION_SECONDS = 4
MAX_DURATION_SECONDS = 10
REFERENCE_TYPES = ("image/png", "image/jpeg", "image/webp")
MOST_REFERENCE_BYTES = 50 * 1024 * 1024

GEMINI_VEO_MODEL = "veo-3.0-generate-001"
OPENAI_VIDEO_MODEL = "sora-2"

_GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
_OPENAI_BASE = "https://api.openai.com/v1/videos"
_OPENAI_SIZES: Mapping[VideoAspectRatio, str] = {
    "16:9": "1280x720",
    "9:16": "720x1280",
    "1:1": "720x720",
}
_OPENAI_WORKING = frozenset({"queued", "in_progress"})

_WAIT_SECONDS = 600.0
POLL_SECONDS = 2.0
MAX_POLLS = 180
wait: Callable[[float], Awaitable[None]] = asyncio.sleep  # noqa: TID251 - a default tests replace

NO_VIDEO_PROVIDER = (
    "Video generation isn't configured yet. Add a Google Gemini API key (GEMINI_API_KEY) "
    "or an OpenAI API key (OPENAI_API_KEY) in Settings to generate videos."
)


@dataclass(frozen=True)
class VideoReference:
    """A reference picture used to guide image-to-video generation."""

    name: str
    media_type: str
    content: bytes


@dataclass(frozen=True)
class VideoRequest:
    """Parameters for one video generation call."""

    prompt: str
    aspect_ratio: VideoAspectRatio = "16:9"
    duration_seconds: int = 5
    reference_image: VideoReference | None = None


@dataclass(frozen=True)
class GeneratedVideo:
    """The MP4 bytes a video provider returned, with its provider and model metadata."""

    content: bytes
    media_type: str
    provider: str
    model: str
    cost_usd: float | None = None


class VideoNotGenerated(Exception):
    """The provider produced no video; the message is safe to show the user."""

    def __init__(
        self,
        message: str,
        cost_usd: float | None = 0.0,
        *,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.cost_usd = cost_usd
        self.status = status
        self.detail = detail or message


def http_client(timeout: float = _WAIT_SECONDS) -> httpx2.AsyncClient:
    """The HTTP client video generation calls go through; tests replace it."""
    return httpx2.AsyncClient(timeout=timeout)


def configured_provider() -> tuple[VideoProviderId, str] | None:
    """The first configured video provider and its API key: Gemini Veo, then OpenAI."""
    if gemini_key := provider_keys.value("GEMINI_API_KEY"):
        return "gemini", gemini_key
    if openai_key := provider_keys.value("OPENAI_API_KEY"):
        return "openai", openai_key
    return None


async def generate(request: VideoRequest) -> GeneratedVideo:
    """Generate an MP4 clip using the first configured video provider. Raises VideoNotGenerated."""
    configured = configured_provider()
    if configured is None:
        raise VideoNotGenerated(NO_VIDEO_PROVIDER, 0.0)
    provider_id, key = configured
    provider_name = "Google Gemini" if provider_id == "gemini" else "OpenAI"
    try:
        async with http_client() as client, asyncio.timeout(_WAIT_SECONDS):
            if provider_id == "gemini":
                return await _generate_gemini(client, key, request)
            return await _generate_openai(client, key, request)
    except (httpx2.HTTPError, TimeoutError) as error:
        raise VideoNotGenerated(
            f"{provider_name} didn't finish generating the video before timing out.",
            None,
            detail=f"{type(error).__name__}: {error}",
        ) from error


async def _generate_gemini(
    client: httpx2.AsyncClient, key: str, request: VideoRequest
) -> GeneratedVideo:
    headers = {"x-goog-api-key": key}
    instance: dict[str, Any] = {"prompt": request.prompt}
    if request.reference_image is not None:
        instance["image"] = {
            "bytesBase64Encoded": base64.b64encode(request.reference_image.content).decode(),
            "mimeType": request.reference_image.media_type,
        }
    body = {
        "instances": [instance],
        "parameters": {
            "aspectRatio": request.aspect_ratio,
            "durationSeconds": request.duration_seconds,
        },
    }
    response = await client.post(
        f"{_GEMINI_BASE}/models/{GEMINI_VEO_MODEL}:predictLongRunning",
        headers=headers,
        json=body,
    )
    started = _answer(response, "Google Gemini", _gemini_refuses)
    operation = _at(started, "name")
    if not isinstance(operation, str) or not operation.strip():
        raise VideoNotGenerated("Google Gemini returned no video operation to track.", None)
    state = await _poll_gemini_operation(client, headers, operation)
    video_bytes = await _extract_gemini_video(client, headers, state)
    return GeneratedVideo(
        content=video_bytes,
        media_type="video/mp4",
        provider="Google Gemini",
        model=GEMINI_VEO_MODEL,
    )


async def _poll_gemini_operation(
    client: httpx2.AsyncClient, headers: dict[str, str], operation: str
) -> dict[str, Any]:
    url = operation if operation.startswith("http") else f"{_GEMINI_BASE}/{operation.lstrip('/')}"
    for _ in range(MAX_POLLS):
        await wait(POLL_SECONDS)
        polled = await client.get(url, headers=headers)
        if polled.is_error:
            raise VideoNotGenerated(
                f"Google Gemini stopped answering about the video (HTTP {polled.status_code}).",
                None,
                status=polled.status_code,
            )
        raw_state = _json(polled)
        if not isinstance(raw_state, dict):
            raise VideoNotGenerated("Google Gemini returned an unexpected operation status.", None)
        state = cast(dict[str, Any], raw_state)
        if not state.get("done"):
            continue
        if (error := state.get("error")) is not None:
            message = _at(error, "message")
            why = message if isinstance(message, str) and message else "operation failed"
            raise VideoNotGenerated(f"Google Gemini didn't generate the video: {why}", None)
        return state
    raise VideoNotGenerated("Google Gemini timed out while generating the video.", None)


async def _extract_gemini_video(
    client: httpx2.AsyncClient, headers: dict[str, str], state: dict[str, Any]
) -> bytes:
    response = _at(state, "response")
    video_node = _at(response, "generateVideoResponse", "generatedSamples", 0, "video") or _at(
        response, "videos", 0
    )
    encoded = _at(video_node, "bytesBase64Encoded")
    if isinstance(encoded, str) and encoded:
        return _decode_base64(encoded, "Google Gemini")
    uri = _at(video_node, "uri")
    if not isinstance(uri, str) or not uri:
        raise VideoNotGenerated("Google Gemini finished without returning a video file.", None)
    download = await client.get(uri, headers=headers, follow_redirects=True)
    if download.is_error or not download.content:
        raise VideoNotGenerated(
            "Google Gemini generated the video, but downloading it failed.",
            None,
            status=download.status_code,
        )
    return download.content


async def _generate_openai(
    client: httpx2.AsyncClient, key: str, request: VideoRequest
) -> GeneratedVideo:
    headers = {"Authorization": f"Bearer {key}"}
    fields = {
        "model": OPENAI_VIDEO_MODEL,
        "prompt": request.prompt,
        "size": _OPENAI_SIZES[request.aspect_ratio],
        "seconds": str(request.duration_seconds),
    }
    if request.reference_image is not None:
        ref = request.reference_image
        response = await client.post(
            _OPENAI_BASE,
            headers=headers,
            data=fields,
            files={"input_reference": (ref.name, ref.content, ref.media_type)},
        )
    else:
        response = await client.post(_OPENAI_BASE, headers=headers, json=fields)
    started = _answer(response, "OpenAI", _refuses_401_403)
    video_id = _at(started, "id")
    if not isinstance(video_id, str) or not video_id.strip():
        raise VideoNotGenerated("OpenAI returned no video job id.", None)
    await _poll_openai_video(client, headers, video_id, _at(started, "status"))
    download = await client.get(
        f"{_OPENAI_BASE}/{video_id}/content", headers=headers, follow_redirects=True
    )
    if download.is_error or not download.content:
        raise VideoNotGenerated(
            "OpenAI generated the video, but downloading it failed.",
            None,
            status=download.status_code,
        )
    return GeneratedVideo(
        content=download.content,
        media_type="video/mp4",
        provider="OpenAI",
        model=OPENAI_VIDEO_MODEL,
    )


async def _poll_openai_video(
    client: httpx2.AsyncClient,
    headers: dict[str, str],
    video_id: str,
    initial_status: object,
) -> None:
    if initial_status == "completed":
        return
    if initial_status not in (None, *_OPENAI_WORKING):
        raise VideoNotGenerated(f"OpenAI didn't generate the video ({initial_status}).", None)
    for _ in range(MAX_POLLS):
        await wait(POLL_SECONDS)
        polled = await client.get(f"{_OPENAI_BASE}/{video_id}", headers=headers)
        if polled.is_error:
            raise VideoNotGenerated(
                f"OpenAI stopped answering about the video (HTTP {polled.status_code}).",
                None,
                status=polled.status_code,
            )
        state = _json(polled)
        status = _at(state, "status")
        if status in _OPENAI_WORKING:
            continue
        if status == "completed":
            return
        reason = _at(state, "error", "message") or status or "failed"
        raise VideoNotGenerated(f"OpenAI didn't generate the video: {reason}", None)
    raise VideoNotGenerated("OpenAI timed out while generating the video.", None)


def _answer(
    response: httpx2.Response,
    provider_name: str,
    refuses: Callable[[httpx2.Response], bool],
) -> dict[str, Any]:
    if refuses(response):
        logger.info("%s refused the video key: HTTP %d", provider_name, response.status_code)
        raise VideoNotGenerated(
            f"{provider_name} refused the API key, so no video was generated. "
            "Check the key in Settings.",
            0.0,
            status=response.status_code,
        )
    if response.is_error:
        reason = _reason(response) or _failure(response, provider_name)
        logger.warning("%s generated no video: HTTP %d", provider_name, response.status_code)
        raise VideoNotGenerated(
            f"{provider_name} didn't generate the video: {reason}",
            0.0,
            status=response.status_code,
            detail=reason,
        )
    parsed = _json(response)
    if not isinstance(parsed, dict):
        raise VideoNotGenerated(f"{provider_name} returned an unexpected answer.", None, status=200)
    return cast(dict[str, Any], parsed)


def _refuses_401_403(response: httpx2.Response) -> bool:
    return response.status_code in (401, 403)


def _gemini_refuses(response: httpx2.Response) -> bool:
    if response.status_code in (401, 403):
        return True
    if response.status_code != 400:
        return False
    details = _at(_json(response), "error", "details")
    if not isinstance(details, list):
        return False
    return any(_at(item, "reason") == "API_KEY_INVALID" for item in cast(list[Any], details))


def _decode_base64(encoded: str, provider_name: str) -> bytes:
    try:
        content = base64.b64decode(encoded, validate=True)
    except binascii.Error as error:
        raise VideoNotGenerated(f"{provider_name} returned invalid video data.", None) from error
    if not content:
        raise VideoNotGenerated(f"{provider_name} returned empty video data.", None)
    return content


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _at(said: Any, *path: str | int) -> Any:
    for step in path:
        try:
            said = said[step]
        except (LookupError, TypeError):
            return None
    return said


def _reason(response: httpx2.Response) -> str | None:
    said = _json(response)
    for path in (("error", "message"), ("message",), ("detail",), ("error",)):
        words = _at(said, *path)
        if isinstance(words, str) and words:
            return words
    return None


def _failure(response: httpx2.Response, provider_name: str) -> str:
    status = response.status_code
    if status == 402:
        return "the account is out of credit (HTTP 402)"
    if status == 429:
        return "too many requests for now (HTTP 429)"
    if status >= 500:
        return f"a problem on {provider_name}'s side (HTTP {status})"
    return f"the request was turned down (HTTP {status})"
