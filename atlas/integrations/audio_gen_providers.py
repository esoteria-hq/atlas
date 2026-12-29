"""Audio generation providers (`GenerateAudio`): local TTS server, installed local Kokoro ONNX,
OpenAI TTS (`/v1/audio/speech`), Deepgram Aura-2, and ElevenLabs (`/v1/text-to-speech`). Never
leaks API keys in logs or error messages."""

import asyncio
import io
import logging
import re
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import quote

import httpx2

from atlas import config_voice, local_tts, provider_keys, tts_models
from atlas.model_providers import AddressRefused, server_address

logger = logging.getLogger(__name__)

type AudioFormat = Literal["mp3", "wav"]
type AudioProviderId = Literal["tts-server", "kokoro", "openai", "deepgram", "elevenlabs"]

AUDIO_FORMATS: tuple[AudioFormat, ...] = ("mp3", "wav")
MIN_SPEED = 0.5
MAX_SPEED = 2.0
MAX_SCRIPT_CHARS = 4_096

OPENAI_TTS_MODEL = "gpt-4o-mini-tts"
OPENAI_DEFAULT_VOICE = "alloy"
ELEVENLABS_MODEL = "eleven_multilingual_v2"
ELEVENLABS_DEFAULT_VOICE = "21m00Tcm4TlvDq8ikWAM"
_ELEVENLABS_VOICE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

_ELEVENLABS_VOICES: Mapping[str, str] = {
    "rachel": "21m00Tcm4TlvDq8ikWAM",
    "adam": "pNInz6obpgDQGcFmaJgB",
    "bella": "EXAVITQu4vr4xnSDxMaL",
    "josh": "TxGEqnHWrfWFTfGW9XjX",
}

_MEDIA_TYPES: Mapping[AudioFormat, str] = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
}

_WAIT_SECONDS = 120.0

NO_AUDIO_PROVIDER = (
    "Audio generation isn't configured yet. Enable local voice (Kokoro or a local TTS server) "
    "in Settings › Voice, or add an OpenAI (OPENAI_API_KEY), Deepgram (DEEPGRAM_API_KEY), "
    "or ElevenLabs (ELEVENLABS_API_KEY) API key in Settings."
)


@dataclass(frozen=True)
class AudioRequest:
    """Parameters for one spoken audio generation call."""

    script: str
    voice: str | None = None
    speed: float = 1.0
    format: AudioFormat = "mp3"


@dataclass(frozen=True)
class GeneratedAudio:
    """The audio bytes synthesized by a provider, with its provider, voice, and format metadata."""

    content: bytes
    media_type: str
    provider: str
    model: str
    voice: str
    format: AudioFormat
    cost_usd: float | None = None


class AudioNotGenerated(Exception):
    """The provider produced no audio; the message is safe to show the user."""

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
    """The HTTP client audio generation calls go through; tests replace it."""
    return httpx2.AsyncClient(timeout=timeout)


def _select_provider() -> AudioProviderId | None:
    if config_voice.configured_tts_server() is not None:
        return "tts-server"
    if (
        local_tts.on_disk(tts_models.DEFAULT_LOCAL) is not None
        and config_voice.configured_tts_model() != tts_models.DEEPGRAM_AURA_2.id
    ):
        return "kokoro"
    if provider_keys.value("OPENAI_API_KEY"):
        return "openai"
    if provider_keys.value("DEEPGRAM_API_KEY"):
        return "deepgram"
    if provider_keys.value("ELEVENLABS_API_KEY"):
        return "elevenlabs"
    return None


async def generate(request: AudioRequest) -> GeneratedAudio:
    """Synthesize spoken audio using the best available local or cloud TTS provider."""
    provider = _select_provider()
    if provider is None:
        raise AudioNotGenerated(NO_AUDIO_PROVIDER, 0.0)
    if provider == "kokoro":
        return await _generate_kokoro(request)
    if provider == "tts-server":
        return await _generate_tts_server(request)
    if provider == "openai":
        key = provider_keys.value("OPENAI_API_KEY") or ""
        return await _generate_openai(key, request)
    if provider == "deepgram":
        key = provider_keys.value("DEEPGRAM_API_KEY") or ""
        return await _generate_deepgram(key, request)
    key = provider_keys.value("ELEVENLABS_API_KEY") or ""
    return await _generate_elevenlabs(key, request)


async def _generate_kokoro(request: AudioRequest) -> GeneratedAudio:
    installed = local_tts.on_disk(tts_models.DEFAULT_LOCAL)
    if installed is None:
        raise AudioNotGenerated(NO_AUDIO_PROVIDER, 0.0)
    voice = _resolve_kokoro_voice(request.voice)
    try:
        mp3_bytes = await asyncio.to_thread(
            local_tts.synthesize_mp3, request.script, voice, installed
        )
        content = (
            await asyncio.to_thread(_mp3_to_wav, mp3_bytes)
            if request.format == "wav"
            else mp3_bytes
        )
    except local_tts.LocalTtsUnavailable as error:
        raise AudioNotGenerated(str(error), 0.0, detail=str(error)) from error
    except Exception as error:
        logger.warning("Local Kokoro audio generation failed: %s", error)
        raise AudioNotGenerated(
            "Atlas's local voice couldn't generate that audio clip.",
            0.0,
            detail=f"{type(error).__name__}: {error}",
        ) from error
    return GeneratedAudio(
        content=content,
        media_type=_MEDIA_TYPES[request.format],
        provider="Local",
        model=tts_models.DEFAULT_LOCAL.id,
        voice=voice,
        format=request.format,
        cost_usd=0.0,
    )


def _resolve_kokoro_voice(asked: str | None) -> str:
    if asked and tts_models.local_voice(asked):
        return asked
    saved = config_voice.configured_tts_voice()
    if saved and tts_models.local_voice(saved):
        return saved
    return tts_models.DEFAULT_LOCAL_VOICE


def _mp3_to_wav(mp3_bytes: bytes) -> bytes:
    """Decode MP3 bytes to 16-bit mono WAV bytes via PyAV."""
    import av

    pcm_chunks: list[bytes] = []
    sample_rate = local_tts.SAMPLE_RATE
    channels = 1
    in_container = cast(Any, av.open(io.BytesIO(mp3_bytes), mode="r"))
    with in_container as container:
        resampler = av.AudioResampler(format="s16", layout="mono")
        for frame in container.decode(audio=0):
            sample_rate = int(frame.sample_rate or sample_rate)
            pcm_chunks.extend(bytes(resampled.planes[0]) for resampled in resampler.resample(frame))
    return _wrap_pcm_as_wav(b"".join(pcm_chunks), sample_rate=sample_rate, channels=channels)


async def _generate_tts_server(request: AudioRequest) -> GeneratedAudio:
    server = config_voice.configured_tts_server()
    if server is None:
        raise AudioNotGenerated(NO_AUDIO_PROVIDER, 0.0)
    try:
        normalized = server_address(server.address).url
    except AddressRefused as refused:
        raise AudioNotGenerated(str(refused), 0.0) from refused
    url = _speech_url(normalized)
    voice = request.voice or server.voice
    key = provider_keys.value(tts_models.SERVER_KEY_NAME)
    headers = {"Authorization": f"Bearer {key.strip()}"} if key and key.strip() else {}
    payload = {
        "model": server.model,
        "input": request.script,
        "voice": voice,
        "response_format": request.format,
        "speed": request.speed,
    }
    content = await _post_audio(
        url,
        provider_name="Local TTS server",
        headers=headers,
        json_body=payload,
    )
    return GeneratedAudio(
        content=content,
        media_type=_MEDIA_TYPES[request.format],
        provider="Local server",
        model=server.model,
        voice=voice,
        format=request.format,
        cost_usd=0.0,
    )


async def _generate_openai(key: str, request: AudioRequest) -> GeneratedAudio:
    voice = request.voice or OPENAI_DEFAULT_VOICE
    payload = {
        "model": OPENAI_TTS_MODEL,
        "input": request.script,
        "voice": voice,
        "response_format": request.format,
        "speed": request.speed,
    }
    content = await _post_audio(
        "https://api.openai.com/v1/audio/speech",
        provider_name="OpenAI",
        headers={"Authorization": f"Bearer {key}"},
        json_body=payload,
    )
    return GeneratedAudio(
        content=content,
        media_type=_MEDIA_TYPES[request.format],
        provider="OpenAI",
        model=OPENAI_TTS_MODEL,
        voice=voice,
        format=request.format,
    )


async def _generate_deepgram(key: str, request: AudioRequest) -> GeneratedAudio:
    voice = request.voice or tts_models.DEFAULT_DEEPGRAM_VOICE
    params: dict[str, str] = {"model": voice, "mip_opt_out": "true"}
    if request.format == "wav":
        params["encoding"] = "linear16"
        params["container"] = "wav"
    else:
        params["encoding"] = "mp3"
    content = await _post_audio(
        "https://api.deepgram.com/v1/speak",
        provider_name="Deepgram",
        headers={"Authorization": f"Token {key}"},
        params=params,
        json_body={"text": request.script},
    )
    return GeneratedAudio(
        content=content,
        media_type=_MEDIA_TYPES[request.format],
        provider="Deepgram",
        model=voice,
        voice=voice,
        format=request.format,
    )


async def _generate_elevenlabs(key: str, request: AudioRequest) -> GeneratedAudio:
    asked = (request.voice or "").strip()
    voice_id = _ELEVENLABS_VOICES.get(asked.lower(), asked) if asked else ELEVENLABS_DEFAULT_VOICE
    if not _ELEVENLABS_VOICE_ID.fullmatch(voice_id):
        raise AudioNotGenerated(
            "ElevenLabs voice must be a known voice name or a valid voice ID.",
            0.0,
        )
    output_format = "mp3_44100_128" if request.format == "mp3" else "pcm_24000"
    accept = "audio/mpeg" if request.format == "mp3" else "application/octet-stream"
    raw = await _post_audio(
        f"https://api.elevenlabs.io/v1/text-to-speech/{quote(voice_id, safe='')}",
        provider_name="ElevenLabs",
        headers={"xi-api-key": key, "Accept": accept},
        params={"output_format": output_format},
        json_body={
            "text": request.script,
            "model_id": ELEVENLABS_MODEL,
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "speed": request.speed,
            },
        },
    )
    content = (
        _wrap_pcm_as_wav(raw, sample_rate=24_000, channels=1) if request.format == "wav" else raw
    )
    return GeneratedAudio(
        content=content,
        media_type=_MEDIA_TYPES[request.format],
        provider="ElevenLabs",
        model=ELEVENLABS_MODEL,
        voice=asked or "rachel",
        format=request.format,
    )


async def _post_audio(
    url: str,
    *,
    provider_name: str,
    headers: dict[str, str],
    json_body: dict[str, Any],
    params: dict[str, str] | None = None,
) -> bytes:
    try:
        async with http_client() as client, asyncio.timeout(_WAIT_SECONDS):
            response = await client.post(url, headers=headers, params=params, json=json_body)
    except (httpx2.HTTPError, TimeoutError) as error:
        raise AudioNotGenerated(
            f"{provider_name} didn't answer, so no audio was generated.",
            None,
            detail=f"{type(error).__name__}: {error}",
        ) from error
    if response.status_code in (401, 403):
        logger.info("%s refused the audio key: HTTP %d", provider_name, response.status_code)
        raise AudioNotGenerated(
            f"{provider_name} refused the API key, so no audio was generated. "
            "Check the key in Settings.",
            0.0,
            status=response.status_code,
        )
    if response.is_error:
        reason = _reason(response) or _failure(response, provider_name)
        logger.warning("%s generated no audio: HTTP %d", provider_name, response.status_code)
        raise AudioNotGenerated(
            f"{provider_name} didn't generate the audio: {reason}",
            0.0,
            status=response.status_code,
            detail=reason,
        )
    if not response.content:
        raise AudioNotGenerated(
            f"{provider_name} returned empty audio.",
            None,
            status=response.status_code,
        )
    return response.content


def _speech_url(normalized_address: str) -> str:
    base = normalized_address.rstrip("/")
    if base.endswith("/audio/speech"):
        return base
    if base.endswith("/v1"):
        return f"{base}/audio/speech"
    return f"{base}/v1/audio/speech"


def _wrap_pcm_as_wav(pcm: bytes, *, sample_rate: int, channels: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(pcm)
    return buf.getvalue()


def _reason(response: httpx2.Response) -> str | None:
    try:
        said: Any = response.json()
    except ValueError:
        return None
    for path in (
        ("error", "message"),
        ("detail", "message"),
        ("detail",),
        ("message",),
        ("error",),
    ):
        value: Any = said
        for step in path:
            if isinstance(value, dict):
                value = cast(dict[str, Any], value).get(step)
            else:
                value = None
                break
        if isinstance(value, str) and value:
            return value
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
