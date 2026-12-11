"""The speech-to-text settings: the speech model config.yaml's `voice:` chooses, Deepgram's model
from models.yaml, and `voice:`'s language and keyterms (`atlas.config` describes the files). A
meeting's names need only the keyterms, so they read without the model."""

import logging
import os
from dataclasses import dataclass
from typing import Any, cast

from atlas import paths, speech_models
from atlas.config_file import load, section
from atlas.speech_models import SpeechModel

logger = logging.getLogger(__name__)

AUTO_LANGUAGE = "auto"
DEEPGRAM_MULTILINGUAL = "multi"

SPEECH_LANGUAGE_OPTIONS: tuple[tuple[str, str], ...] = (
    ("auto", "Auto-detect (multilingual)"),
    ("en", "English"),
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

SPEECH_VOICE_OPTIONS: tuple[tuple[str, str, str], ...] = (
    ("aura-2-thalia-en", "Thalia", "Clear, warm · English"),
    ("aura-2-andromeda-en", "Andromeda", "Expressive, casual · English"),
    ("aura-2-helena-en", "Helena", "Calm, professional · English"),
    ("aura-2-apollo-en", "Apollo", "Confident, casual · English"),
    ("aura-2-arcas-en", "Arcas", "Natural, smooth · English"),
    ("aura-2-orion-en", "Orion", "Approachable, calm · English"),
)


@dataclass(frozen=True)
class SpeechToTextConfig:
    model: str
    language: str
    keyterms: tuple[str, ...]


def speech_to_text() -> SpeechToTextConfig:
    """The STT model from models.yaml, with the user's `voice:` language (defaulting to Deepgram's
    multilingual auto-detect `multi`) and keyterms."""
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
    """The language the user set under `voice: language:` (an ISO 639-1 code), for a cloud
    service to listen for; None, which lets the service auto-detect, when unset or `auto`."""
    language = _voice().get("language")
    if not isinstance(language, str):
        return None
    cleaned = language.strip().lower()
    if not cleaned or cleaned in (AUTO_LANGUAGE, DEEPGRAM_MULTILINGUAL):
        return None
    return cleaned


def configured_voice_language() -> str:
    """The user's chosen speech language code, or `auto` when multilingual auto-detect is active."""
    return voice_language() or AUTO_LANGUAGE


def configured_tts_voice() -> str | None:
    """The user's chosen Deepgram Aura-2 voice under `voice: tts_voice:`, or None when unset."""
    voice = _voice().get("tts_voice")
    return voice.strip() if isinstance(voice, str) and voice.strip() else None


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
