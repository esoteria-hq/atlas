"""Settings › Speech: the RPC descriptors that list the speech models, choose one, download, stop
or delete a local one, and save, test or remove a cloud provider's key."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.speech import (
    SpeechGetParams,
    SpeechKeyResult,
    SpeechModelParams,
    SpeechProviderParams,
    SpeechSaveKeyParams,
    SpeechView,
)

SPEECH_GET = MethodContract(
    "speech.get",
    SpeechGetParams,
    SpeechView,
    "Every speech model Atlas can hear the user with, local ones with their downloads and cloud"
    " ones with whether their provider's key is there, and the one chosen. Never a key.",
)
SPEECH_CHOOSE = MethodContract(
    "speech.choose",
    SpeechModelParams,
    SpeechView,
    "Listen with this model from the next press, file or meeting on, no restart. Refused (invalid"
    " params) for a model Atlas doesn't know, a local one not on this computer yet, or a cloud one"
    " whose provider has no key.",
)
SPEECH_DOWNLOAD = MethodContract(
    "speech.download",
    SpeechModelParams,
    SpeechView,
    "Start downloading a local model in the engine's background; speech.get says how far it has"
    " got. Refused (invalid params) for an id that isn't a local model.",
)
SPEECH_CANCEL = MethodContract(
    "speech.cancel",
    SpeechModelParams,
    SpeechView,
    "Stop a local model's download; nothing half-fetched stays. Refused (invalid params) for an"
    " id that isn't a local model.",
)
SPEECH_DELETE = MethodContract(
    "speech.delete",
    SpeechModelParams,
    SpeechView,
    "Delete a local model from this computer. Refused (invalid params) for the model Atlas"
    " listens with now, or an id that isn't a local model.",
)
SPEECH_SAVE_KEY = MethodContract(
    "speech.save_key",
    SpeechSaveKeyParams,
    SpeechKeyResult,
    "Try the user's key on Atlas's short built-in clip with the provider's model and keep it in"
    " the key file only if the provider heard it. Refused (invalid params) when the text can't be"
    " a key; nothing is kept unless it works.",
)
SPEECH_TEST_KEY = MethodContract(
    "speech.test_key",
    SpeechProviderParams,
    SpeechKeyResult,
    "Try the provider's saved key on Atlas's short built-in clip and say plainly whether it works."
    " Keeps nothing.",
)
SPEECH_REMOVE_KEY = MethodContract(
    "speech.remove_key",
    SpeechProviderParams,
    SpeechView,
    "Forget the provider's key from the key file. When Atlas listened with that provider, it"
    " listens with the local default again.",
)

SPEECH_METHODS = (
    SPEECH_GET,
    SPEECH_CHOOSE,
    SPEECH_DOWNLOAD,
    SPEECH_CANCEL,
    SPEECH_DELETE,
    SPEECH_SAVE_KEY,
    SPEECH_TEST_KEY,
    SPEECH_REMOVE_KEY,
)
