"""Unified voice-memo speech dispatcher: routes each stretch to built-in local Kokoro-82M ONNX
(free default), an optional local OpenAI-compatible TTS server (such as Voicebox or Qwen3-TTS),
or cloud Deepgram Aura-2."""

import hashlib
from dataclasses import dataclass

from atlas import local_tts, provider_keys
from atlas.integrations import deepgram_speak, tts_server
from atlas.integrations.deepgram_speak import SpeakFailed
from atlas.integrations.tts_server import TtsServerFailed
from atlas.local_tts import LocalTtsDownloads, LocalTtsUnavailable
from atlas.tts_models import (
    SERVER_KEY_NAME,
    DeepgramTtsChoice,
    LocalTtsChoice,
    ServerTtsChoice,
    TtsChoice,
)


@dataclass(frozen=True)
class SpokenAudio:
    """One synthesized voice-memo stretch ready to cache and return over RPC."""

    data: bytes
    media_type: str
    provider: str
    model: str
    cost_usd: float


class SpeakUnavailable(Exception):
    """Speech could not be synthesized; message is user-facing."""

    def __init__(
        self,
        message: str,
        *,
        billed: bool = False,
        status: int | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(message)
        self.billed = billed
        self.status = status
        self.detail = detail or message


def media_type_of(audio: bytes) -> str:
    """Detect the MIME type of cached voice-memo audio bytes."""
    if audio.startswith(b"RIFF") and audio[8:12] == b"WAVE":
        return "audio/wav"
    if audio.startswith(b"OggS"):
        return "audio/ogg"
    return deepgram_speak.MEDIA_TYPE


def cache_voice_key(choice: TtsChoice, words: str) -> str:
    """Stable cache key for `voice_memo_audio.voice`, preserving plain Aura-2 voice ids
    (docs/adr/2026-12-13-atlas-speaks-voice-memos-locally-by-default.md). The local voice's names
    the words too, so audio kept from before its stretches were cut finer is never played for
    other words."""
    match choice:
        case DeepgramTtsChoice(voice=voice):
            return voice
        case LocalTtsChoice(model=model, voice=voice):
            return f"{model.id}:{voice}:{hashlib.sha256(words.encode()).hexdigest()[:16]}"
        case ServerTtsChoice(model=model, voice=voice):
            return f"tts-server:{model}:{voice}"


def trace_provider(choice: TtsChoice) -> tuple[str, str]:
    """`(provider, model)` names recorded on the `paid_calls` speech trace."""
    match choice:
        case DeepgramTtsChoice(voice=voice):
            return "Deepgram", voice
        case LocalTtsChoice(model=model, voice=voice):
            return "Local", f"{model.id}/{voice}"
        case ServerTtsChoice(model=model, voice=voice):
            return "Local server", f"{model}/{voice}"


async def speak_stretch(
    text: str,
    choice: TtsChoice,
    *,
    downloads: LocalTtsDownloads,
) -> SpokenAudio:
    """Synthesize `text` using the resolved `choice`."""
    match choice:
        case LocalTtsChoice(model=model, voice=voice):
            try:
                audio = await local_tts.speak(text, voice, model, downloads)
            except LocalTtsUnavailable as error:
                raise SpeakUnavailable(str(error), detail=str(error)) from error
            return SpokenAudio(
                data=audio,
                media_type=deepgram_speak.MEDIA_TYPE,
                provider="Local",
                model=f"{model.id}/{voice}",
                cost_usd=0.0,
            )
        case ServerTtsChoice(address=address, model=model, voice=voice):
            try:
                audio, media_type = await tts_server.speak(
                    text,
                    address=address,
                    model=model,
                    voice=voice,
                    key=provider_keys.value(SERVER_KEY_NAME),
                )
            except TtsServerFailed as error:
                raise SpeakUnavailable(
                    str(error), status=error.status, detail=error.detail
                ) from error
            return SpokenAudio(
                data=audio,
                media_type=media_type,
                provider="Local server",
                model=f"{model}/{voice}",
                cost_usd=0.0,
            )
        case DeepgramTtsChoice(voice=voice):
            try:
                audio = await deepgram_speak.speak(text, voice)
            except SpeakFailed as error:
                raise SpeakUnavailable(
                    str(error), billed=error.billed, status=error.status, detail=error.detail
                ) from error
            return SpokenAudio(
                data=audio,
                media_type=deepgram_speak.MEDIA_TYPE,
                provider="Deepgram",
                model=voice,
                cost_usd=deepgram_speak.cost(text),
            )
