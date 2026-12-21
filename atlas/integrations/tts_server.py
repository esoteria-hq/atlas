"""OpenAI-compatible local TTS server client (such as Voicebox, Qwen3-TTS, or Kokoro-FastAPI):
probes and speaks through `POST /v1/audio/speech`."""

from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from atlas.model_providers import AddressRefused, server_address

_CHECK_TIMEOUT = 20.0
_SPEAK_TIMEOUT = 60.0
_STREAM_CHUNK_BYTES = 4_800  # 100 ms of 24 kHz mono Int16 PCM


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


_MEDIA_ALIASES: dict[str, str] = {
    "audio/mpeg": "audio/mpeg",
    "audio/mp3": "audio/mpeg",
    "audio/wav": "audio/wav",
    "audio/x-wav": "audio/wav",
    "audio/ogg": "audio/ogg",
    "audio/opus": "audio/opus",
}


def _detect_media_type(content_type: str, body: bytes) -> str | None:
    cleaned = content_type.split(";")[0].strip().lower()
    if cleaned in _MEDIA_ALIASES:
        return _MEDIA_ALIASES[cleaned]
    if body.startswith(b"RIFF") and body[8:12] == b"WAVE":
        return "audio/wav"
    if body.startswith(b"OggS"):
        return "audio/ogg"
    if body.startswith(b"ID3") or body[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2"):
        return "audio/mpeg"
    return cleaned if cleaned.startswith("audio/") else None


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


def _is_raw_pcm(content_type: str) -> bool:
    cleaned = content_type.split(";")[0].strip().lower()
    return cleaned in ("audio/pcm", "audio/l16", "application/octet-stream", "")


def _decode_to_pcm24(body: bytes) -> bytes:
    """Decode WAV/MP3/OGG audio returned by a TTS server into 24 kHz mono Int16 PCM."""
    import io
    from typing import Any, cast

    import av

    resampler = av.AudioResampler(format="s16", layout="mono", rate=24_000)
    out = bytearray()
    with cast(Any, av.open(io.BytesIO(body))) as container:
        for frame in container.decode(audio=0):
            for resampled in resampler.resample(frame):
                out.extend(bytes(resampled.planes[0]))
        for resampled in resampler.resample(None):
            out.extend(bytes(resampled.planes[0]))
    return bytes(out)


@dataclass(frozen=True)
class TtsServerStreamRequest:
    """Parameters for one streaming PCM request against a local OpenAI-compatible TTS server."""

    address: str
    model: str
    voice: str
    key: str | None = None
    speed: float = 1.0


async def _raise_stream_error(response: httpx.Response) -> None:
    if response.status_code in (401, 403):
        raise TtsServerFailed(
            "Your local TTS server refused its API key.",
            status=response.status_code,
        )
    if response.is_error:
        detail = (await response.aread()).decode("utf-8", errors="replace")[:300]
        raise TtsServerFailed(
            f"Your local TTS server answered HTTP {response.status_code}.",
            status=response.status_code,
            detail=detail,
        )


async def _iter_aligned_pcm(response: httpx.Response) -> AsyncIterator[bytes]:
    carry = b""
    got_any = False
    async for chunk in response.aiter_bytes(_STREAM_CHUNK_BYTES):
        if not chunk:
            continue
        data = carry + chunk
        usable = len(data) - (len(data) % 2)
        carry = data[usable:]
        if usable > 0:
            got_any = True
            yield data[:usable]
    if not got_any:
        raise TtsServerFailed(
            "Your local TTS server returned no usable audio.",
            status=response.status_code,
        )


async def speak_pcm_stream(text: str, req: TtsServerStreamRequest) -> AsyncIterator[bytes]:
    """Stream 24 kHz mono Int16 PCM from an OpenAI-compatible local TTS server."""
    try:
        normalized = server_address(req.address).url
    except AddressRefused as refused:
        raise TtsServerFailed(str(refused)) from refused
    payload = {
        "model": req.model,
        "input": text,
        "voice": req.voice,
        "response_format": "pcm",
        "speed": max(0.5, min(2.0, float(req.speed))),
    }
    try:
        async with (
            http_client(timeout=_SPEAK_TIMEOUT) as client,
            client.stream(
                "POST", _speech_url(normalized), json=payload, headers=_headers(req.key)
            ) as response,
        ):
            await _raise_stream_error(response)
            if _is_raw_pcm(response.headers.get("content-type", "")):
                async for frame in _iter_aligned_pcm(response):
                    yield frame
                return
            body = await response.aread()
            if not body:
                raise TtsServerFailed(
                    "Your local TTS server returned no usable audio.",
                    status=response.status_code,
                )
            pcm = _decode_to_pcm24(body)
            for offset in range(0, len(pcm), _STREAM_CHUNK_BYTES):
                yield pcm[offset : offset + _STREAM_CHUNK_BYTES]
    except TtsServerFailed:
        raise
    except httpx.HTTPError as error:
        raise TtsServerFailed(
            "Atlas couldn't reach your local TTS server. Check that it is running.",
            detail=f"{type(error).__name__}: {error}",
        ) from error
