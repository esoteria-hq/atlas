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


@dataclass(frozen=True)
class SpeechToTextConfig:
    model: str
    language: str
    keyterms: tuple[str, ...]


def speech_to_text() -> SpeechToTextConfig:
    """The STT model from models.yaml, with the user's `voice:` language and keyterms."""
    stt = section(load(paths.models_file()), "stt")
    return SpeechToTextConfig(
        model=str(stt["model"]),
        language=str(_voice().get("language", "en")),
        keyterms=voice_keyterms(),
    )


def voice_keyterms() -> tuple[str, ...]:
    """The words the user listed under config.yaml's `voice: keyterms:`; none unless a list."""
    terms = _voice().get("keyterms")
    return tuple(str(term) for term in cast(list[Any], terms)) if isinstance(terms, list) else ()


def speech_model() -> SpeechModel:
    """The model Atlas hears the user with, in Dictate, Compose, chat and meetings: `voice:`'s
    `speech_model` by its id (`speech_models.CHOICES`). With none, a profile that already used
    Deepgram keeps it, so no setting switches where its audio goes nor starts a large download:
    its meetings went there (`meeting_transcription: deepgram`), or the engine has a Deepgram key
    and nothing says otherwise. Every other profile hears the user on this computer."""
    voice = _voice()
    chosen = voice.get("speech_model")
    if chosen is None:
        meetings = voice.get("meeting_transcription")
        keyed = meetings is None and bool(os.environ.get(speech_models.DEEPGRAM_NOVA_3.key))
        if meetings == "deepgram" or keyed:
            return speech_models.DEEPGRAM_NOVA_3
        return speech_models.DEFAULT
    model = speech_models.choice(str(chosen))
    if model is None:
        logger.warning("voice.speech_model %r is no model Atlas knows; listening locally", chosen)
        return speech_models.DEFAULT
    return model


def _voice() -> dict[str, Any]:
    voice = load(paths.config_file()).get("voice")
    return cast(dict[str, Any], voice) if isinstance(voice, dict) else {}
