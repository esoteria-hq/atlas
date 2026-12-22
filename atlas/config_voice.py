"""The speech-to-text settings: the speech model config.yaml's `voice:` chooses, Deepgram's model
from models.yaml, and `voice:`'s language and keyterms (`atlas.config` describes the files). A
meeting's names need only the keyterms, so they read without the model."""

import logging
import os
from dataclasses import dataclass
from typing import Any, cast

from atlas import key_file, paths, speech_models, tts_models
from atlas.config_file import load, section
from atlas.speech_models import SpeechModel
from atlas.tts_models import (
    DEEPGRAM_AURA_2,
    DEFAULT_DEEPGRAM_VOICE,
    DEFAULT_LOCAL,
    DEFAULT_LOCAL_VOICE,
    SERVER_DEFAULT_MODEL,
    SERVER_DEFAULT_VOICE,
    SERVER_ID,
    DeepgramTtsChoice,
    LocalTtsChoice,
    ServerTtsChoice,
    TtsChoice,
    TtsServerConfig,
)

logger = logging.getLogger(__name__)

DEFAULT_LANGUAGE = "en"
AUTO_LANGUAGE = "auto"
DEEPGRAM_MULTILINGUAL = "multi"

SPEECH_LANGUAGE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("en", "English"),
    ("auto", "Auto-detect (multilingual)"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("hi", "Hindi"),
    ("it", "Italian"),
    ("pt", "Portuguese"),
    ("nl", "Dutch"),
    ("ja", "Japanese"),
    ("ko", "Korean"),
    ("zh", "Chinese"),
)

SPEECH_VOICE_OPTIONS: tuple[tuple[str, str, str], ...] = tuple(
    (voice.id, voice.name, voice.note) for voice in DEEPGRAM_AURA_2.voices
)


@dataclass(frozen=True)
class SpeechToTextConfig:
    model: str
    language: str
    keyterms: tuple[str, ...]


def speech_to_text() -> SpeechToTextConfig:
    """The STT model from models.yaml, with the user's `voice:` language (defaulting to English,
    or Deepgram's multilingual auto-detect `multi` when explicitly set to `auto`) and keyterms."""
    stt = section(load(paths.models_file()), "stt")
    return SpeechToTextConfig(
        model=str(stt["model"]),
        language=voice_language() or DEEPGRAM_MULTILINGUAL,
        keyterms=voice_keyterms(),
    )


def voice_keyterms() -> tuple[str, ...]:
    """The words the user listed under config.yaml's `voice: keyterms:`; none unless a list."""
    terms = _voice().get("keyterms")
    return tuple(str(term) for term in cast(list[Any], terms)) if isinstance(terms, list) else ()


def voice_language() -> str | None:
    """The language under `voice: language:` (an ISO 639-1 code), defaulting to English when unset;
    None when explicitly set to `auto` or `multi` so multilingual backends auto-detect."""
    language = _voice().get("language")
    if not isinstance(language, str):
        return DEFAULT_LANGUAGE
    cleaned = language.strip().lower()
    if not cleaned:
        return DEFAULT_LANGUAGE
    if cleaned in (AUTO_LANGUAGE, DEEPGRAM_MULTILINGUAL):
        return None
    return cleaned


def configured_voice_language() -> str:
    """The user's chosen speech language code (default `en`), or `auto` when multilingual
    auto-detect is explicitly active."""
    return voice_language() or AUTO_LANGUAGE


def configured_tts_voice() -> str | None:
    """The user's chosen voice-memo voice under `voice: tts_voice:`, or None when unset."""
    voice = _voice().get("tts_voice")
    return voice.strip() if isinstance(voice, str) and voice.strip() else None


def configured_tts_model() -> str | None:
    """The explicit TTS backend id under `voice: tts_model:`, or None when left automatic."""
    model = _voice().get("tts_model")
    return model.strip() if isinstance(model, str) and model.strip() else None


def configured_tts_server() -> TtsServerConfig | None:
    """The user's configured OpenAI-compatible local TTS server under `voice: tts_server:`, or
    None when unset."""
    raw = _voice().get("tts_server")
    if not isinstance(raw, dict):
        return None
    data = cast(dict[str, Any], raw)
    address = data.get("address")
    if not isinstance(address, str) or not address.strip():
        return None
    model = data.get("model")
    voice = data.get("voice")
    return TtsServerConfig(
        address=address.strip(),
        model=model.strip() if isinstance(model, str) and model.strip() else SERVER_DEFAULT_MODEL,
        voice=voice.strip() if isinstance(voice, str) and voice.strip() else SERVER_DEFAULT_VOICE,
    )


def _default_deepgram_voice() -> str:
    voice = section(load(paths.models_file()), "tts").get("voice")
    return voice if isinstance(voice, str) and voice.strip() else DEFAULT_DEEPGRAM_VOICE


def _has_deepgram_key() -> bool:
    name = DEEPGRAM_AURA_2.key
    return bool(key_file.values({name}).get(name) or os.environ.get(name))


def _explicit_tts_choice(
    explicit_model: str | None, saved_voice: str | None, server: TtsServerConfig | None
) -> TtsChoice | None:
    if explicit_model == DEFAULT_LOCAL.id:
        voice = (
            saved_voice
            if saved_voice and tts_models.local_voice(saved_voice)
            else DEFAULT_LOCAL_VOICE
        )
        return LocalTtsChoice(model=DEFAULT_LOCAL, voice=voice)
    if explicit_model == SERVER_ID and server is not None:
        return ServerTtsChoice(address=server.address, model=server.model, voice=server.voice)
    if explicit_model == DEEPGRAM_AURA_2.id:
        voice = (
            saved_voice
            if saved_voice and tts_models.deepgram_voice(saved_voice)
            else _default_deepgram_voice()
        )
        return DeepgramTtsChoice(voice=voice)
    return None


def tts_choice(*, has_deepgram: bool | None = None) -> TtsChoice:
    """The active TTS backend and voice for voice memos: explicit `voice.tts_model` wins;
    otherwise a saved voice or server picks its backend, a profile with a Deepgram key keeps
    Deepgram Aura-2, and every other self-hosted profile speaks locally with Kokoro-82M ONNX."""
    saved_voice = configured_tts_voice()
    server = configured_tts_server()
    if (explicit := _explicit_tts_choice(configured_tts_model(), saved_voice, server)) is not None:
        return explicit
    if saved_voice and tts_models.local_voice(saved_voice):
        return LocalTtsChoice(model=DEFAULT_LOCAL, voice=saved_voice)
    if saved_voice and tts_models.deepgram_voice(saved_voice):
        return DeepgramTtsChoice(voice=saved_voice)
    if server is not None:
        return ServerTtsChoice(address=server.address, model=server.model, voice=server.voice)
    keyed = _has_deepgram_key() if has_deepgram is None else has_deepgram
    if keyed:
        return DeepgramTtsChoice(voice=_default_deepgram_voice())
    return LocalTtsChoice(model=DEFAULT_LOCAL, voice=DEFAULT_LOCAL_VOICE)


def explicit_speech_model() -> SpeechModel | None:
    """The model named by `voice: speech_model:` in config.yaml, or None when unset."""
    return _chosen()


def speech_model(
    *, has_deepgram: bool | None = None, has_openai: bool | None = None
) -> SpeechModel:
    """The model Atlas hears the user with in Dictate, Compose and chat recordings: `voice:`'s
    `speech_model` by its id (`speech_models.CHOICES`). With none, a Deepgram key keeps Deepgram;
    on platforms without a local runtime (Windows), falls back to OpenAI transcription when an
    OpenAI key is available. Every other profile hears the user on this computer."""
    if (chosen := _chosen()) is not None:
        return chosen
    keyed_deepgram = (
        has_deepgram
        if has_deepgram is not None
        else bool(os.environ.get(speech_models.DEEPGRAM_NOVA_3.key))
    )
    if keyed_deepgram:
        return speech_models.DEEPGRAM_NOVA_3
    keyed_openai = (
        has_openai
        if has_openai is not None
        else bool(os.environ.get(speech_models.OPENAI_TRANSCRIBE.key))
    )
    if not speech_models.runtime_supported() and keyed_openai:
        return speech_models.OPENAI_TRANSCRIBE
    return speech_models.DEFAULT


def meeting_speech_model(
    *, has_deepgram: bool | None = None, has_openai: bool | None = None
) -> SpeechModel:
    """The model Atlas hears meetings with: `speech_model` when chosen; otherwise Deepgram when
    chosen for meetings (`meeting_transcription: deepgram`), and on platforms without a local
    runtime (Windows), automatic fallback to Deepgram or OpenAI when keyed."""
    if (chosen := _chosen()) is not None:
        return chosen
    if _voice().get("meeting_transcription") == "deepgram":
        return speech_models.DEEPGRAM_NOVA_3
    if not speech_models.runtime_supported():
        keyed_deepgram = (
            has_deepgram
            if has_deepgram is not None
            else bool(os.environ.get(speech_models.DEEPGRAM_NOVA_3.key))
        )
        if keyed_deepgram:
            return speech_models.DEEPGRAM_NOVA_3
        keyed_openai = (
            has_openai
            if has_openai is not None
            else bool(os.environ.get(speech_models.OPENAI_TRANSCRIBE.key))
        )
        if keyed_openai:
            return speech_models.OPENAI_TRANSCRIBE
    return speech_models.DEFAULT


def chosen_speech_model() -> SpeechModel | None:
    """Explicit `voice.speech_model` in `config.yaml`, or None when left automatic."""
    return _chosen()


def _chosen() -> SpeechModel | None:
    chosen = _voice().get("speech_model")
    if chosen is None:
        return None
    model = speech_models.choice(str(chosen))
    if model is None:
        logger.warning("voice.speech_model %r is no model Atlas knows; listening locally", chosen)
        return speech_models.DEFAULT
    return model


def _voice() -> dict[str, Any]:
    voice = load(paths.config_file()).get("voice")
    return cast(dict[str, Any], voice) if isinstance(voice, dict) else {}
