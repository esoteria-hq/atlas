"""Settings › Voice and keys: RPC descriptors for speech-to-text status and Deepgram API key."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.speech import (
    SpeechGetParams,
    SpeechRemoveKeyParams,
    SpeechSaveKeyParams,
    SpeechSettingsView,
)

SPEECH_GET = MethodContract(
    "speech.get",
    SpeechGetParams,
    SpeechSettingsView,
    "Read the active speech-to-text model, local Parakeet status, and whether a Deepgram key is"
    " saved.",
)
SPEECH_SAVE_KEY = MethodContract(
    "speech.save_key",
    SpeechSaveKeyParams,
    SpeechSettingsView,
    "Seal a Deepgram API key with the Vault key so Dictate, Compose, and meetings can use Deepgram"
    " immediately.",
)
SPEECH_REMOVE_KEY = MethodContract(
    "speech.remove_key",
    SpeechRemoveKeyParams,
    SpeechSettingsView,
    "Remove the saved Deepgram API key from this profile.",
)

SPEECH_METHODS = (SPEECH_GET, SPEECH_SAVE_KEY, SPEECH_REMOVE_KEY)
