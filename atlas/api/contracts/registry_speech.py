"""Settings › Voice and keys speech-to-text RPC descriptors."""

from typing import Any

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.speech import (
    SpeechGetParams,
    SpeechRemoveDeepgramKeyParams,
    SpeechSaveDeepgramKeyParams,
    SpeechView,
)

SPEECH_GET = MethodContract(
    "speech.get",
    SpeechGetParams,
    SpeechView,
    "The active speech-to-text model, whether local speech is supported on this engine, and"
    " whether Deepgram or OpenAI transcription keys are available. Never returns a key.",
)
SPEECH_SAVE_DEEPGRAM_KEY = MethodContract(
    "speech.save_deepgram_key",
    SpeechSaveDeepgramKeyParams,
    SpeechView,
    "Save a Deepgram API key sealed in the profile's credentials folder and return the updated"
    " speech view.",
)
SPEECH_REMOVE_DEEPGRAM_KEY = MethodContract(
    "speech.remove_deepgram_key",
    SpeechRemoveDeepgramKeyParams,
    SpeechView,
    "Remove the profile's saved Deepgram API key and return the updated speech view.",
)

SPEECH_METHODS: tuple[MethodContract[Any, Any], ...] = (
    SPEECH_GET,
    SPEECH_SAVE_DEEPGRAM_KEY,
    SPEECH_REMOVE_DEEPGRAM_KEY,
)
