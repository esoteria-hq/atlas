"""Gemini's own API for the two video Subagent types, which run on Gemini
(docs/specs/2026-11-01-subagents.md)."""

import asyncio
import base64
import contextlib
import json
import logging
import sqlite3
import time
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Literal, cast

import httpx

from atlas import config
from atlas.credential_values import remember
from atlas.harness.model_apis import GEMINI
from atlas.harness.model_call_limits import Heard
from atlas.harness.model_errors import AllowanceUsedUp
from atlas.harness.openai_transport import (
    CallTraced,
    ModelError,
    ModelNotSetUp,
    ModelReply,
    ModelRequest,
    OpenAITransport,
    StreamPart,
    TextDelta,
    missing_key,
)
from atlas.harness.own_model import NOTHING, OwnKeyRoute
from atlas.harness.wall_clock import utc_now
from atlas.pictures import YOUTUBE_LINK, Picture, VideoSegment
from atlas.store import allowances, traces
from atlas.store.sessions import Message
from atlas.store.usage import Usage
from atlas.text_security import redact

logger = logging.getLogger(__name__)

# A call's reply may take a while: the model watches the whole video first.
_WAIT_SECONDS = 300.0
INLINE_MAX_BYTES = 20_000_000
LONG_VIDEO_SECONDS = 20 * 60
DEFAULT_CHAPTER_SECONDS = 20 * 60
POLL_SECONDS = 1.0
_POLL_ATTEMPTS = 90
_GEMINI_UPLOAD = "https://generativelanguage.googleapis.com/upload/v1beta/files"
_NOT_SET_UP = (
    "Atlas can't watch videos: it has no video model. Say so when a video matters, and never claim"
    " you watched one."
)

type MediaResolution = Literal["LOW", "MEDIUM", "HIGH"]


@dataclass(frozen=True)
class ChapterOptions:
    """Slicing bounds and resolution controls for `chapter_segments`."""

    chapter_seconds: float = DEFAULT_CHAPTER_SECONDS
    overlap_seconds: float = 0.0
    low_resolution: bool | None = None
    fps: float | None = None


def video_segment(
    picture: Picture,
    segment: VideoSegment,
    *,
    low_resolution: bool | None = None,
) -> Picture:
    """Attach Gemini `videoMetadata` bounds and resolution hints to a video or YouTube `Picture`."""
    if segment.start_seconds is not None and segment.start_seconds < 0:
        raise ValueError("start_seconds must be non-negative")
    if segment.end_seconds is not None and segment.end_seconds <= 0:
        raise ValueError("end_seconds must be positive")
    if (
        segment.start_seconds is not None
        and segment.end_seconds is not None
        and segment.end_seconds <= segment.start_seconds
    ):
        raise ValueError("end_seconds must be greater than start_seconds")
    if segment.fps is not None and segment.fps <= 0:
        raise ValueError("fps must be positive")
    if segment.duration_seconds is not None and segment.duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    span = (
        segment.end_seconds - segment.start_seconds
        if segment.start_seconds is not None and segment.end_seconds is not None
        else None
    )
    auto_low = (
        segment.duration_seconds is not None and segment.duration_seconds > LONG_VIDEO_SECONDS
    ) or (span is not None and span > LONG_VIDEO_SECONDS)
    use_low = (segment.low_resolution or auto_low) if low_resolution is None else low_resolution
    return replace(picture, video=replace(segment, low_resolution=use_low))


def chapter_segments(
    picture: Picture,
    total_seconds: float,
    options: ChapterOptions | None = None,
) -> list[Picture]:
    """Slice a long video or YouTube link into sequential time-bounded Gemini segments."""
    opts = options or ChapterOptions()
    if total_seconds <= 0:
        raise ValueError("total_seconds must be positive")
    if opts.chapter_seconds <= 0:
        raise ValueError("chapter_seconds must be positive")
    if opts.overlap_seconds < 0 or opts.overlap_seconds >= opts.chapter_seconds:
        raise ValueError("overlap_seconds must be in [0, chapter_seconds)")
    use_low = (
        total_seconds > LONG_VIDEO_SECONDS if opts.low_resolution is None else opts.low_resolution
    )
    step = opts.chapter_seconds - opts.overlap_seconds
    segments: list[Picture] = []
    start = 0.0
    while start < total_seconds:
        end = min(total_seconds, start + opts.chapter_seconds)
        segments.append(
            video_segment(
                picture,
                VideoSegment(
                    start_seconds=start,
                    end_seconds=end,
                    fps=opts.fps,
                    duration_seconds=total_seconds,
                    low_resolution=use_low,
                ),
                low_resolution=use_low,
            )
        )
        if end >= total_seconds:
            break
        start += step
    return segments


def client() -> httpx.AsyncClient:
    """The HTTP client a call goes out on; tests replace it with one on a fake Gemini."""
    return httpx.AsyncClient(timeout=_WAIT_SECONDS)


class GeminiTransport(OpenAITransport):
    """`OpenAITransport`'s calls, billing, spending cap, Traces and errors, through Gemini's
    `generateContent` with the key file's `key` (None: every call fails, saying it isn't set up)."""

    reports_events = False

    def __init__(
        self,
        key: str | None,
        *,
        model: str,
        profile: str,
        database: sqlite3.Connection | None = None,
        clock: Callable[[], datetime] = utc_now,
    ) -> None:
        self._key = key
        self._media_resolution: MediaResolution | None = None
        self._http: httpx.AsyncClient | None = None
        self._http_factory: Callable[[], httpx.AsyncClient] | None = None
        self._http_loop: asyncio.AbstractEventLoop | None = None
        if key:
            remember(key)
        own: OwnKeyRoute | None = None
        try:
            super().__init__(None, model=model, profile=profile, database=database, clock=clock)
        except ValueError:
            own = OwnKeyRoute(GEMINI, NOTHING, 900_000)
            super().__init__(
                None, model=model, profile=profile, database=database, own=own, clock=clock
            )
        self._own = None

    def with_media_resolution(self, resolution: MediaResolution | None) -> "GeminiTransport":
        """Override Gemini `generationConfig.mediaResolution` for calls on this transport."""
        self._media_resolution = resolution
        return self

    def _http_client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if (
            self._http is not None
            and not self._http.is_closed
            and self._http_factory is client
            and self._http_loop is loop
        ):
            return self._http
        self._http = client()
        self._http_factory = client
        self._http_loop = loop
        return self._http

    async def aclose(self) -> None:
        """Close the reusable HTTP client if one was opened."""
        if self._http is not None and not self._http.is_closed:
            await self._http.aclose()
        self._http = None
        self._http_factory = None
        self._http_loop = None

    @property
    def atlas_key(self) -> bool:
        return bool(self._key)

    async def stream(
        self, request: ModelRequest, *, heard: Heard = None
    ) -> AsyncGenerator[StreamPart]:
        if config.model_allowance_used_up():
            raise AllowanceUsedUp()
        async for part in self._stream(request, heard):
            yield part

    async def _stream(self, request: ModelRequest, heard: Heard) -> AsyncGenerator[StreamPart]:
        if not self._key:
            logger.error("no Gemini key on the server: %s is missing", self._api.key_name)
            raise ModelNotSetUp(_NOT_SET_UP, cause=missing_key(self._api))
        uploaded: list[str] = []
        uploaded_uris: dict[int, str] = {}
        scope = f"{self._profile}:{request.cache_scope}"
        reservation = self._reserve(self.estimated_cost(request))
        text, usage, first_token, actual, traced = "", Usage(), None, 0.0, None
        ending: traces.CallStatus = "cut"
        failure: tuple[int | None, str | None, str] | None = None
        try:
            started = time.time()  # noqa: TID251 - measures how long a real call took
            http = self._http_client()
            try:
                uploaded, uploaded_uris = await _upload_large_media(
                    http, self._key, request, self._api.base_url
                )
            except httpx.HTTPError as error:
                logger.warning("Gemini upload failed: %s", error)
                failure = (None, "unreachable", redact(f"Gemini didn't answer: {error}"))
                raise ModelError("Atlas couldn't reach its video model.") from error
            body = _body(request, uploaded_uris, media_resolution=self._media_resolution)
            traced = traces.begin(
                self._database,
                _recorded(body, self.model, scope),
                model=self.model,
                now=started,
                runs_own=request.runs_own,
            )
            if traced is not None:
                yield CallTraced(traced.id)
            taken = self._clock()
            actual = None
            try:
                response = await http.post(
                    f"{self._api.base_url}/models/{self.model}:generateContent",
                    headers={"x-goog-api-key": self._key},
                    json=body,
                )
            except httpx.HTTPError as error:
                logger.warning("Gemini didn't answer: %s", error)
                failure = (None, "unreachable", redact(f"Gemini didn't answer: {error}"))
                raise ModelError("Atlas couldn't reach its video model.") from error
            finally:
                for name in uploaded:
                    with contextlib.suppress(httpx.HTTPError):
                        await http.delete(
                            f"{self._api.base_url}/{name}",
                            headers={"x-goog-api-key": self._key},
                        )
            first_token = time.time()  # noqa: TID251 - measures how long a real call took
            if response.status_code >= 400:
                logger.warning(
                    "Gemini refused a call (%s): %s", response.status_code, response.text[:2000]
                )
                actual = 0.0 if response.status_code < 500 else None
                failure = _refused(response)
                raise ModelError(
                    "Atlas's video model couldn't take this request.", status=response.status_code
                )
            try:
                answer: dict[str, Any] = response.json()
            except ValueError as error:
                failure = (response.status_code, "unreadable", "Gemini's answer wasn't JSON")
                raise ModelError("Atlas's video model gave no answer.") from error
            usage = self._used(answer, taken)
            actual = usage.cost_usd
            said = _text(answer)
            if said is None:
                failure = (None, "no-answer", redact(f"Gemini gave no answer: {_feedback(answer)}"))
                raise ModelError("Atlas's video model gave no answer.")
            text = said
            yield TextDelta(text)
            ending = "answered"
            yield ModelReply(
                self.model,
                text,
                usage=usage,
                call_id=traced.id if traced else None,
                truncated=_is_truncated(answer),
            )
        finally:
            allowances.settle(reservation, actual)
            traces.ended(
                traced,
                status="failed" if failure else ending,
                output=traces.Output(text),
                usage=usage,
                first_token_at=first_token,
                now=time.time(),  # noqa: TID251 - measures how long a real call took
                error=failure,
            )

    def _used(self, answer: dict[str, Any], taken: datetime) -> Usage:
        reported: dict[str, Any] = answer.get("usageMetadata") or {}
        cached = int(reported.get("cachedContentTokenCount", 0))
        thoughts = int(reported.get("thoughtsTokenCount", 0))
        return self._price.bill(
            input_tokens=int(reported.get("promptTokenCount", 0)) - cached,
            cached_tokens=cached,
            cache_write_tokens=0,
            output_tokens=int(reported.get("candidatesTokenCount", 0)) + thoughts,
            reasoning_tokens=thoughts,
            at=taken,
        )


def _recorded(body: dict[str, Any], model: str, scope: str) -> dict[str, Any]:
    """The call as its Trace keeps it; `scope` isn't sent, as Gemini takes no prompt cache key."""
    return {
        "model": model,
        "instructions": body["systemInstruction"]["parts"][0]["text"],
        "input": body["contents"],
        "generationConfig": body["generationConfig"],
        "scope": scope,
    }


def _refused(response: httpx.Response) -> tuple[int | None, str | None, str]:
    try:
        answered: Any = response.json()
    except ValueError:
        answered = None
    error = cast(dict[str, Any], answered).get("error") if isinstance(answered, dict) else None
    said = cast(dict[str, Any], error) if isinstance(error, dict) else {}
    message = str(said.get("message") or response.text[:2000])
    code = said.get("status")
    status = response.status_code
    return status, str(code) if code else None, redact(f"Gemini error {status}: {message}")


def _duration_offset(seconds: float) -> str:
    if seconds == int(seconds):
        return f"{int(seconds)}s"
    return f"{seconds:.3f}".rstrip("0").rstrip(".") + "s"


def _video_metadata(segment: VideoSegment | None) -> dict[str, Any] | None:
    if segment is None:
        return None
    meta: dict[str, Any] = {}
    if segment.start_seconds is not None:
        meta["startOffset"] = _duration_offset(segment.start_seconds)
    if segment.end_seconds is not None:
        meta["endOffset"] = _duration_offset(segment.end_seconds)
    if segment.fps is not None:
        meta["fps"] = segment.fps
    return meta or None


def _needs_low_resolution(request: ModelRequest, uploaded_uris: dict[int, str]) -> bool:
    for message in request.history:
        if message.role == "tool":
            continue
        for picture in message.pictures:
            if picture.media_type.startswith("video/") and id(picture) in uploaded_uris:
                return True
            segment = picture.video
            if segment is None:
                continue
            if segment.low_resolution:
                return True
            if (
                segment.duration_seconds is not None
                and segment.duration_seconds > LONG_VIDEO_SECONDS
            ):
                return True
            if (
                segment.start_seconds is not None
                and segment.end_seconds is not None
                and (segment.end_seconds - segment.start_seconds) > LONG_VIDEO_SECONDS
            ):
                return True
    return False


def _body(
    request: ModelRequest,
    uploaded_uris: dict[int, str] | None = None,
    *,
    media_resolution: MediaResolution | None = None,
) -> dict[str, Any]:
    uris = uploaded_uris or {}
    resolution = media_resolution or ("LOW" if _needs_low_resolution(request, uris) else None)
    generation_config: dict[str, Any] = {"maxOutputTokens": request.answer_tokens}
    if resolution is not None:
        generation_config["mediaResolution"] = resolution
    return {
        "systemInstruction": {"parts": [{"text": request.instructions}]},
        "contents": [
            _content(message, uris) for message in request.history if message.role != "tool"
        ],
        "generationConfig": generation_config,
    }


def _content(message: Message, uploaded_uris: dict[int, str]) -> dict[str, Any]:
    sent = redact(message.content if message.api_content is None else message.api_content)
    parts: list[dict[str, Any]] = [{"text": sent}] if sent else []
    for picture in message.pictures:
        metadata = _video_metadata(picture.video)
        if picture.media_type == YOUTUBE_LINK:
            part: dict[str, Any] = {"file_data": {"file_uri": picture.data}}
        elif id(picture) in uploaded_uris:
            part = {
                "file_data": {
                    "mime_type": picture.media_type,
                    "file_uri": uploaded_uris[id(picture)],
                }
            }
        else:
            part = {"inline_data": {"mime_type": picture.media_type, "data": picture.data}}
        if metadata is not None:
            part["videoMetadata"] = metadata
        parts.append(part)
    return {"role": "model" if message.role == "assistant" else "user", "parts": parts}


async def _upload_large_media(
    http: httpx.AsyncClient, key: str, request: ModelRequest, base_url: str
) -> tuple[list[str], dict[int, str]]:
    """Upload media attachments over `INLINE_MAX_BYTES` via Gemini's resumable Files API."""
    names: list[str] = []
    uris: dict[int, str] = {}
    for message in request.history:
        if message.role == "tool":
            continue
        for picture in message.pictures:
            if picture.media_type == YOUTUBE_LINK:
                continue
            if not (
                picture.media_type.startswith("video/") or picture.media_type.startswith("audio/")
            ):
                continue
            raw = base64.b64decode(picture.data)
            if len(raw) <= INLINE_MAX_BYTES:
                continue
            name, uri = await _upload_one(http, key, picture, raw, base_url)
            if name:
                names.append(name)
            uris[id(picture)] = uri
    return names, uris


async def _upload_one(
    http: httpx.AsyncClient, key: str, picture: Picture, raw: bytes, base_url: str
) -> tuple[str, str]:
    start = await http.post(
        _GEMINI_UPLOAD,
        headers={
            "x-goog-api-key": key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(raw)),
            "X-Goog-Upload-Header-Content-Type": picture.media_type,
        },
        json={"file": {"display_name": "atlas-media"}},
    )
    upload_url = start.headers.get("x-goog-upload-url")
    if start.status_code >= 400 or not upload_url:
        raise ModelError("Atlas couldn't upload this media file to its video model.")
    done = await http.post(
        upload_url,
        headers={
            "Content-Length": str(len(raw)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        content=raw,
    )
    if done.status_code >= 400:
        raise ModelError("Atlas couldn't finish uploading this media file to its video model.")
    payload = cast(dict[str, Any], done.json())
    info = cast(dict[str, Any], payload.get("file") or {})
    uri = str(info.get("uri") or "")
    name = str(info.get("name") or "")
    if not uri:
        raise ModelError("Atlas's video model returned no file URI for the uploaded media.")
    state = str(info.get("state") or "ACTIVE")
    for _ in range(_POLL_ATTEMPTS):
        if state == "ACTIVE":
            return name, uri
        if state == "FAILED":
            raise ModelError("Atlas's video model couldn't process this media file.")
        await asyncio.sleep(POLL_SECONDS)  # noqa: TID251 - polls external file processing
        poll = await http.get(f"{base_url}/{name}", headers={"x-goog-api-key": key})
        if poll.status_code >= 400:
            raise ModelError(
                "Atlas couldn't check the uploaded media file with its video model.",
                status=poll.status_code,
            )
        polled = cast(dict[str, Any], poll.json())
        state = str(polled.get("state") or "ACTIVE")
    raise ModelError("Atlas's video model took too long to process this media file.")


def _text(answer: dict[str, Any]) -> str | None:
    candidates = cast(list[dict[str, Any]], answer.get("candidates") or [])
    if not candidates:
        logger.warning("Gemini gave no answer: %s", _feedback(answer))
        return None
    content = cast(dict[str, Any], candidates[0].get("content") or {})
    parts = cast(list[dict[str, Any]], content.get("parts") or [])
    return "".join(str(part.get("text", "")) for part in parts if not part.get("thought"))


def _is_truncated(answer: dict[str, Any]) -> bool:
    raw: object = answer.get("candidates")
    if isinstance(raw, list) and raw and isinstance(raw[0], dict):
        return cast(dict[str, Any], raw[0]).get("finishReason") == "MAX_TOKENS"
    return False


def _feedback(answer: dict[str, Any]) -> str:
    return json.dumps(answer.get("promptFeedback") or {})
