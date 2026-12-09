"""Settings › Models › Audio (Audio understanding): RPC descriptors for cloud and local audio
understanding models."""

from atlas.api.contracts.audio import (
    AudioGetParams,
    AudioKeyCheckView,
    AudioKeyResult,
    AudioModelParams,
    AudioProviderParams,
    AudioRemoveServerParams,
    AudioSaveKeyParams,
    AudioSaveServerParams,
    AudioTestKeyParams,
    AudioView,
)
from atlas.api.contracts.registry_types import MethodContract

AUDIO_GET = MethodContract(
    "audio.get",
    AudioGetParams,
    AudioView,
    "Every native audio understanding provider (cloud and local server), whether its key is set,"
    " and the active model id. Never returns a key.",
)
AUDIO_CHOOSE = MethodContract(
    "audio.choose",
    AudioModelParams,
    AudioView,
    "Listen to raw audio with this model from the next call on, no restart.",
)
AUDIO_SAVE_KEY = MethodContract(
    "audio.save_key",
    AudioSaveKeyParams,
    AudioKeyResult,
    "Verify a cloud audio provider's key, save it in the shared key file, and select its model.",
)
AUDIO_TEST_KEY = MethodContract(
    "audio.test_key",
    AudioTestKeyParams,
    AudioKeyCheckView,
    "Check the typed or saved cloud audio key without changing settings.",
)
AUDIO_REMOVE_KEY = MethodContract(
    "audio.remove_key",
    AudioProviderParams,
    AudioView,
    "Remove the provider's key from the key file and clear the active audio choice if it used it.",
)
AUDIO_SAVE_SERVER = MethodContract(
    "audio.save_server",
    AudioSaveServerParams,
    AudioKeyResult,
    "Verify a local OpenAI-compatible audio model server and activate it for offline audio"
    " understanding.",
)
AUDIO_REMOVE_SERVER = MethodContract(
    "audio.remove_server",
    AudioRemoveServerParams,
    AudioView,
    "Forget the configured local audio model server.",
)

AUDIO_METHODS = (
    AUDIO_GET,
    AUDIO_CHOOSE,
    AUDIO_SAVE_KEY,
    AUDIO_TEST_KEY,
    AUDIO_REMOVE_KEY,
    AUDIO_SAVE_SERVER,
    AUDIO_REMOVE_SERVER,
)
