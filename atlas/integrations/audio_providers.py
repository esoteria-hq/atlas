"""Provider key checks and native audio understanding calls for Settings › Models › Audio and
the `ListenToAudio` tool."""

import asyncio
import base64
import contextlib
import mimetypes
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import httpx
import httpx2

from atlas.audio_models import AudioModel, AudioProvider, CloudAudioProviderId
from atlas.integrations.public_address import PublicOnly
from atlas.model_providers import AddressRefused, server_address

_CHECK_SECONDS = 20.0
_LISTEN_SECONDS = 180.0
_GEMINI = "https://generativelanguage.googleapis.com/v1beta"
_GEMINI_UPLOAD = "https://generativelanguage.googleapis.com/upload/v1beta/files"
INLINE_MAX_BYTES = 20_000_000
POLL_SECONDS = 1.0
_POLL_ATTEMPTS = 90

_AUDIO_FORMATS: dict[str, str] = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/mp4": "mp4",
    "audio/aac": "aac",
    "audio/ogg": "ogg",
    "audio/opus": "opus",
    "audio/flac": "flac",
    "audio/webm": "webm",
}


@dataclass(frozen=True)
class KeyCheck:
    """Whether an audio key or local server worked, in a sentence for Settings."""

    works: bool
    said: str


class AudioListenFailed(Exception):
    """Native audio understanding failed; message is user-facing."""


_AUDIO_ENDINGS = (".mp3", ".m4a", ".wav", ".aac", ".ogg", ".oga", ".opus", ".flac", ".webm")
_UNTYPED = ("", "application/octet-stream", "binary/octet-stream")
_DOWNLOAD_SECONDS = 90.0


def download_client() -> httpx.AsyncClient:
    """SSRF-safe HTTP client for downloading public HTTPS audio files; tests replace it."""
    return httpx.AsyncClient(
        timeout=_DOWNLOAD_SECONDS,
        follow_redirects=True,
        trust_env=False,
        transport=PublicOnly(),
    )


async def download_url(url: str, most_bytes: int) -> tuple[str, str, bytes]:
    """Download a public HTTPS audio file up to `most_bytes`, validating content-type or ending."""
    async with download_client() as http, http.stream("GET", url) as answer:
        if answer.status_code != 200:
            raise ValueError(f"The link answered HTTP {answer.status_code}.")
        name = answer.url.path.rsplit("/", 1)[-1]
        media_type = answer.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type in _UNTYPED and name.lower().endswith(_AUDIO_ENDINGS):
            media_type = mimetypes.guess_type(name)[0] or ""
        if not media_type.startswith("audio/") and not name.lower().endswith(_AUDIO_ENDINGS):
            raise ValueError("That link does not point to an audio file.")
        if not media_type.startswith("audio/"):
            media_type = mimetypes.guess_type(name)[0] or "audio/mpeg"
        held = bytearray()
        async for chunk in answer.aiter_bytes():
            held += chunk
            if len(held) > most_bytes:
                raise ValueError(f"The audio file is bigger than {most_bytes // 1_000_000} MB.")
    if not held:
        raise ValueError("The audio file at that link is empty.")
    fallback = "audio" + (mimetypes.guess_extension(media_type) or ".mp3")
    return name or fallback, media_type, bytes(held)


def http_client(timeout: float = _CHECK_SECONDS) -> httpx2.AsyncClient:
    """HTTP client used for audio key checks and native audio calls; tests replace it."""
    return httpx2.AsyncClient(timeout=timeout)


def _json(response: httpx2.Response) -> Any:
    try:
        return response.json()
    except ValueError:
        return None


def _refuses_401_403(response: httpx2.Response) -> bool:
    return response.status_code in (401, 403)


def _gemini_refuses(response: httpx2.Response) -> bool:
    if response.status_code in (401, 403):
        return True
    if response.status_code != 400:
        return False
    said = _json(response)
    if not isinstance(said, dict):
        return False
    err = cast(dict[str, Any], said).get("error")
    details = cast(dict[str, Any], err).get("details") if isinstance(err, dict) else None
    if not isinstance(details, list):
        return False
    return any(
        isinstance(item, dict) and cast(dict[str, Any], item).get("reason") == "API_KEY_INVALID"
        for item in cast(list[Any], details)
    )


@dataclass(frozen=True)
class _CheckSpec:
    request: Callable[[str], httpx2.Request]
    refuses: Callable[[httpx2.Response], bool] = _refuses_401_403


_SPECS: dict[CloudAudioProviderId, _CheckSpec] = {
    "gemini": _CheckSpec(
        lambda key: httpx2.Request("GET", f"{_GEMINI}/models", headers={"x-goog-api-key": key}),
        refuses=_gemini_refuses,
    ),
    "openai": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}
        )
    ),
    "mistral": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://api.mistral.ai/v1/models", headers={"Authorization": f"Bearer {key}"}
        )
    ),
    "openrouter": _CheckSpec(
        lambda key: httpx2.Request(
            "GET", "https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"}
        )
    ),
}


async def check_key(provider: AudioProvider, key: str) -> KeyCheck:
    """Check whether cloud audio `provider` accepts `key`."""
    if provider.id == "model-server":
        return KeyCheck(False, "Configure the local server address instead of a cloud key.")
    spec = _SPECS[provider.id]
    try:
        async with http_client() as client:
            response = await client.send(spec.request(key))
    except httpx2.HTTPError:
        return KeyCheck(False, f"Atlas couldn't reach {provider.name}. Try again.")
    if spec.refuses(response):
        return KeyCheck(False, f"{provider.name} refused this key. Check you copied all of it.")
    if response.is_error:
        return KeyCheck(
            False,
            f"Atlas couldn't check the key ({provider.name} answered HTTP {response.status_code}).",
        )
    return KeyCheck(True, f"Your {provider.name} key works.")


def _server_models_url(base_url: str) -> str:
    clean = base_url.rstrip("/")
    return f"{clean}/models" if clean.endswith("/v1") else f"{clean}/v1/models"


async def check_server(address: str, model: str, key: str | None = None) -> tuple[KeyCheck, str]:
    """Validate and probe a local OpenAI-compatible model server for audio understanding."""
    try:
        parsed = server_address(address)
    except AddressRefused as refused:
        return KeyCheck(False, str(refused)), ""
    clean_model = model.strip()
    if not clean_model:
        return KeyCheck(False, "Enter an audio-capable model ID installed on your server."), (
            parsed.url
        )
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    target = _server_models_url(parsed.url)
    base_v1 = target.removesuffix("/models")
    try:
        async with http_client() as client:
            response = await client.get(target, headers=headers)
    except httpx2.HTTPError:
        return (
            KeyCheck(False, f"Atlas couldn't reach your model server at {parsed.url}."),
            base_v1,
        )
    if response.status_code in (401, 403):
        return KeyCheck(False, "Your model server refused the key."), base_v1
    if response.is_error:
        return (
            KeyCheck(False, f"Your model server answered HTTP {response.status_code}."),
            base_v1,
        )
    return KeyCheck(True, f"Connected to {clean_model} at {base_v1}."), base_v1


async def _gemini_delete(client: httpx2.AsyncClient, key: str, name: str) -> None:
    if not name:
        return
    with contextlib.suppress(httpx2.HTTPError):
        await client.delete(f"{_GEMINI}/{name}", headers={"x-goog-api-key": key})


async def _gemini_upload(
    client: httpx2.AsyncClient, key: str, content: bytes, media_type: str
) -> tuple[str, str]:
    """Upload audio via Gemini resumable Files API; returns `(file_name, file_uri)`."""
    start = await client.post(
        _GEMINI_UPLOAD,
        headers={
            "x-goog-api-key": key,
            "X-Goog-Upload-Protocol": "resumable",
            "X-Goog-Upload-Command": "start",
            "X-Goog-Upload-Header-Content-Length": str(len(content)),
            "X-Goog-Upload-Header-Content-Type": media_type,
        },
        json={"file": {"display_name": "atlas-audio"}},
    )
    upload_url = start.headers.get("x-goog-upload-url")
    if start.is_error or not upload_url:
        raise AudioListenFailed(
            f"Gemini couldn't start the audio upload (HTTP {start.status_code})."
        )
    done = await client.post(
        upload_url,
        headers={
            "Content-Length": str(len(content)),
            "X-Goog-Upload-Offset": "0",
            "X-Goog-Upload-Command": "upload, finalize",
        },
        content=content,
    )
    said = _json(done)
    raw_info = cast(dict[str, Any], said).get("file") if isinstance(said, dict) else None
    if done.is_error or not isinstance(raw_info, dict):
        raise AudioListenFailed(
            f"Gemini couldn't finish the audio upload (HTTP {done.status_code})."
        )
    file_info = cast(dict[str, Any], raw_info)
    if not file_info.get("uri"):
        raise AudioListenFailed(
            f"Gemini couldn't finish the audio upload (HTTP {done.status_code})."
        )
    name = str(file_info.get("name") or "")
    uri = str(file_info["uri"])
    state = str(file_info.get("state") or "ACTIVE")
    try:
        for _ in range(_POLL_ATTEMPTS):
            if state == "ACTIVE":
                return name, uri
            if state == "FAILED":
                raise AudioListenFailed("Gemini couldn't process this audio file.")
            await asyncio.sleep(POLL_SECONDS)  # noqa: TID251 - polls external file processing
            poll = await client.get(f"{_GEMINI}/{name}", headers={"x-goog-api-key": key})
            if poll.is_error:
                raise AudioListenFailed(
                    f"Gemini couldn't check the uploaded audio (HTTP {poll.status_code})."
                )
            polled = _json(poll)
            state = (
                str(cast(dict[str, Any], polled).get("state") or "ACTIVE")
                if isinstance(polled, dict)
                else "FAILED"
            )
        raise AudioListenFailed("Gemini took too long to process this audio file.")
    except BaseException:
        await _gemini_delete(client, key, name)
        raise


async def _listen_gemini(
    client: httpx2.AsyncClient,
    model: AudioModel,
    key: str,
    content: bytes,
    media_type: str,
    prompt: str,
) -> str:
    uploaded_name: str | None = None
    try:
        if len(content) > INLINE_MAX_BYTES:
            uploaded_name, uri = await _gemini_upload(client, key, content, media_type)
            audio_part: dict[str, Any] = {"file_data": {"mime_type": media_type, "file_uri": uri}}
        else:
            audio_part = {
                "inline_data": {
                    "mime_type": media_type,
                    "data": base64.b64encode(content).decode(),
                }
            }
        response = await client.post(
            f"{_GEMINI}/models/{model.model}:generateContent",
            headers={"x-goog-api-key": key},
            json={"contents": [{"role": "user", "parts": [{"text": prompt}, audio_part]}]},
        )
        if response.is_error:
            raise AudioListenFailed(
                f"Google Gemini couldn't listen to this audio (HTTP {response.status_code})."
            )
        said = _json(response)
        raw_candidates = (
            cast(dict[str, Any], said).get("candidates") if isinstance(said, dict) else None
        )
        if not isinstance(raw_candidates, list) or not raw_candidates:
            raise AudioListenFailed("Google Gemini gave no answer for this audio.")
        first_cand = cast(dict[str, Any], raw_candidates[0])
        raw_content = first_cand.get("content")
        raw_parts = (
            cast(dict[str, Any], raw_content).get("parts")
            if isinstance(raw_content, dict)
            else None
        )
        parts: list[Any] = cast(list[Any], raw_parts) if isinstance(raw_parts, list) else []
        text = "".join(
            str(cast(dict[str, Any], part).get("text", ""))
            for part in parts
            if isinstance(part, dict) and not cast(dict[str, Any], part).get("thought")
        ).strip()
        if not text:
            raise AudioListenFailed("Google Gemini gave an empty answer for this audio.")
        return text
    finally:
        if uploaded_name:
            await _gemini_delete(client, key, uploaded_name)


async def _listen_openai_compat(
    client: httpx2.AsyncClient,
    url: str,
    model_name: str,
    provider_name: str,
    key: str | None,
    content: bytes,
    media_type: str,
    prompt: str,
) -> str:
    audio_format = _AUDIO_FORMATS.get(media_type.lower(), "mp3")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    response = await client.post(
        url,
        headers=headers,
        json={
            "model": model_name,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "input_audio",
                            "input_audio": {
                                "data": base64.b64encode(content).decode(),
                                "format": audio_format,
                            },
                        },
                    ],
                }
            ],
        },
    )
    if response.is_error:
        raise AudioListenFailed(
            f"{provider_name} couldn't listen to this audio (HTTP {response.status_code})."
        )
    said = _json(response)
    raw_choices = cast(dict[str, Any], said).get("choices") if isinstance(said, dict) else None
    if not isinstance(raw_choices, list) or not raw_choices:
        raise AudioListenFailed(f"{provider_name} gave no answer for this audio.")
    first_choice = cast(list[Any], raw_choices)[0]
    raw_message = (
        cast(dict[str, Any], first_choice).get("message")
        if isinstance(first_choice, dict)
        else None
    )
    text = (
        str(cast(dict[str, Any], raw_message).get("content") or "").strip()
        if isinstance(raw_message, dict)
        else ""
    )
    if not text:
        raise AudioListenFailed(f"{provider_name} gave an empty answer for this audio.")
    return text


async def listen(
    model: AudioModel,
    key: str | None,
    content: bytes,
    media_type: str,
    question: str,
    *,
    server_url: str | None = None,
) -> str:
    """Send raw audio bytes to `model` to hear speech, tone, music, emotion, or sound effects."""
    prompt = (
        question.strip()
        or "Listen closely to this audio and describe what you hear: spoken words, tone, music,"
        " background sounds, and audio quality."
    )
    try:
        async with http_client(_LISTEN_SECONDS) as client:
            match model.provider.id:
                case "gemini":
                    if not key:
                        raise AudioListenFailed("Add your Google Gemini key in Settings › Audio.")
                    return await _listen_gemini(client, model, key, content, media_type, prompt)
                case "openai":
                    if not key:
                        raise AudioListenFailed("Add your OpenAI key in Settings › Audio.")
                    return await _listen_openai_compat(
                        client,
                        "https://api.openai.com/v1/chat/completions",
                        model.model,
                        model.provider.name,
                        key,
                        content,
                        media_type,
                        prompt,
                    )
                case "mistral":
                    if not key:
                        raise AudioListenFailed("Add your Mistral key in Settings › Audio.")
                    return await _listen_openai_compat(
                        client,
                        "https://api.mistral.ai/v1/chat/completions",
                        model.model,
                        model.provider.name,
                        key,
                        content,
                        media_type,
                        prompt,
                    )
                case "openrouter":
                    if not key:
                        raise AudioListenFailed("Add your OpenRouter key in Settings › Audio.")
                    return await _listen_openai_compat(
                        client,
                        "https://openrouter.ai/api/v1/chat/completions",
                        model.model,
                        model.provider.name,
                        key,
                        content,
                        media_type,
                        prompt,
                    )
                case "model-server":
                    if not server_url:
                        raise AudioListenFailed("Configure your local audio server in Settings.")
                    base = server_url.rstrip("/")
                    endpoint = f"{base}/chat/completions"
                    return await _listen_openai_compat(
                        client,
                        endpoint,
                        model.model,
                        model.provider.name,
                        key,
                        content,
                        media_type,
                        prompt,
                    )
    except httpx2.HTTPError as error:
        raise AudioListenFailed(
            f"Atlas couldn't reach {model.provider.name} to listen to this audio."
        ) from error
