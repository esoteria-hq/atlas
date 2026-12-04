"""The speech-to-text settings: the model from models.yaml and config.yaml's `voice:` language and
keyterms (`atlas.config` describes the files). A meeting's names need only the keyterms, so they
read without the model."""

from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas import paths
from atlas.config_file import load, section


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


def meeting_transcription() -> Literal["local", "deepgram"]:
    """Only an explicit profile choice sends meeting audio to Deepgram."""
    return "deepgram" if _voice().get("meeting_transcription") == "deepgram" else "local"


def _voice() -> dict[str, Any]:
    voice = load(paths.config_file()).get("voice")
    return cast(dict[str, Any], voice) if isinstance(voice, dict) else {}
