"""OpenAI-compatible local TTS server client (such as Voicebox, Qwen3-TTS, or Kokoro-FastAPI):
probes and speaks through `POST /v1/audio/speech`."""

from dataclasses import dataclass

import httpx

from atlas.model_providers import AddressRefused, server_address

_CHECK_TIMEOUT = 20.0
_SPEAK_TIMEOUT = 60.0
_AUDIO_TYPES = ("audio/mpeg", "audio/mp3", "audio/wav", "audio/x-wav", "audio/ogg", "audio/opus")


@dataclass(frozen=True)
class TtsServerCheck:
    """Whether a local TTS server answered with audio, in a sentence for Settings."""

    works: bool
    said: str


class TtsServerFailed(Exception):
    """The local TTS server couldn't speak the memo; message is user-facing."""

    def __init__(
        self, message: str, *, status: int | None = None, detail: str | None = None
    ) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail or message


def http_client(timeout: float = _SPEAK_TIMEOUT) -> httpx.AsyncClient:
    """HTTP client for local TTS server requests; tests replace it."""
    return httpx.AsyncClient(timeout=timeout)


def _speech_url(normalized_address: str) -> str:
    base = normalized_address.rstrip("/")
    if base.endswith("/audio/speech"):
        return base
    if base.endswith("/v1"):
        return f"{base}/audio/speech"
    return f"{base}/v1/audio/speech"


def _headers(key: str | None) -> dict[str, str]:
    if key and key.strip():
        return {"Authorization": f"Bearer {key.strip()}"}
    return {}


def _detect_media_type(content_type: str, body: bytes) -> str | None:
    cleaned = content_type.split(";")[0].strip().lower()
    if cleaned in _AUDIO_TYPES:
        if cleaned == "audio/mp3":
            return "audio/mpeg"
        if cleaned == "audio/x-wav":
            return "audio/wav"
        return cleaned
    if body.startswith(b"RIFF") and body[8:12] == b"WAVE":
        return "audio/wav"
    if body.startswith(b"OggS"):
        return "audio/ogg"
    if body.startswith(b"ID3") or body[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    if cleaned.startswith("audio/"):
        return cleaned
    return None


async def check_server(
    address: str, *, model: str, voice: str, key: str | None = None
) -> tuple[TtsServerCheck, str]:
    """Validate `address` and test `POST /v1/audio/speech` with a short probe."""
    try:
        normalized = server_address(address).url
    except AddressRefused as refused:
        return TtsServerCheck(works=False, said=str(refused)), address.strip()
    url = _speech_url(normalized)
    payload = {
        "model": model.strip(),
        "input": "Hi.",
        "voice": voice.strip(),
        "response_format": "mp3",
    }
    try:
        async with http_client(timeout=_CHECK_TIMEOUT) as client:
            response = await client.post(url, json=payload, headers=_headers(key))
    except httpx.HTTPError:
        return (
            TtsServerCheck(
                works=False,
                said=(
                    f"Atlas couldn't reach the TTS server at {normalized}."
                    " Check that it is running."
                ),
            ),
            normalized,
        )
    if response.status_code in (401, 403):
        return (
            TtsServerCheck(
                works=False,
                said="Your local TTS server refused the API key.",
            ),
            normalized,
        )
    if response.is_error:
        return (
            TtsServerCheck(
                works=False,
                said=(
                    f"The TTS server answered HTTP {response.status_code}."
                    " Check the model and voice."
                ),
            ),
            normalized,
        )
    media_type = _detect_media_type(response.headers.get("content-type", ""), response.content)
    if not response.content or media_type is None:
        return (
            TtsServerCheck(
                works=False,
                said="That server answered, but did not return audio from /v1/audio/speech.",
            ),
            normalized,
        )
    return (
        TtsServerCheck(works=True, said=f"Connected local TTS server ({model.strip()})."),
        normalized,
    )


async def speak(
    text: str, *, address: str, model: str, voice: str, key: str | None = None
) -> tuple[bytes, str]:
    """Speak `text` through an OpenAI-compatible local TTS server; returns `(bytes, media_type)`."""
    try:
        normalized = server_address(address).url
    except AddressRefused as refused:
        raise TtsServerFailed(str(refused)) from refused
    url = _speech_url(normalized)
    payload = {"model": model, "input": text, "voice": voice, "response_format": "mp3"}
    try:
        async with http_client(timeout=_SPEAK_TIMEOUT) as client:
            response = await client.post(url, json=payload, headers=_headers(key))
    except httpx.HTTPError as error:
        raise TtsServerFailed(
            "Atlas couldn't reach your local TTS server. Check that it is running.",
            detail=f"{type(error).__name__}: {error}",
        ) from error
    if response.status_code in (401, 403):
        raise TtsServerFailed(
            "Your local TTS server refused its API key.",
            status=response.status_code,
        )
    if response.is_error:
        raise TtsServerFailed(
            f"Your local TTS server answered HTTP {response.status_code}.",
            status=response.status_code,
            detail=response.text[:300],
        )
    media_type = _detect_media_type(response.headers.get("content-type", ""), response.content)
    if not response.content or media_type is None:
        raise TtsServerFailed(
            "Your local TTS server returned no usable audio.",
            status=response.status_code,
        )
    return response.content, media_type
