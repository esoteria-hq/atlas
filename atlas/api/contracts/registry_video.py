"""Settings › Models › Video: RPC descriptors for listing, choosing, and configuring cloud and
local video understanding models."""

from atlas.api.contracts.registry_types import MethodContract
from atlas.api.contracts.video import (
    VideoGetParams,
    VideoKeyCheckView,
    VideoKeyResult,
    VideoModelParams,
    VideoProviderParams,
    VideoRemoveServerParams,
    VideoSaveKeyParams,
    VideoSaveServerParams,
    VideoTestKeyParams,
    VideoView,
)

VIDEO_GET = MethodContract(
    "video.get",
    VideoGetParams,
    VideoView,
    "Every video understanding provider Atlas supports (cloud and local server), whether its key"
    " is set, and the active video model id. Never returns a key.",
)
VIDEO_CHOOSE = MethodContract(
    "video.choose",
    VideoModelParams,
    VideoView,
    "Watch videos with this model from the next video on, no restart. Refused for an unknown model"
    " or one whose provider key or local server is missing.",
)
VIDEO_SAVE_KEY = MethodContract(
    "video.save_key",
    VideoSaveKeyParams,
    VideoKeyResult,
    "Verify the user's cloud key, store it in the shared key file if accepted, and optionally"
    " choose a model under that provider.",
)
VIDEO_TEST_KEY = MethodContract(
    "video.test_key",
    VideoTestKeyParams,
    VideoKeyCheckView,
    "Check the typed or saved cloud key without modifying stored settings.",
)
VIDEO_REMOVE_KEY = MethodContract(
    "video.remove_key",
    VideoProviderParams,
    VideoView,
    "Remove the provider's key from the key file and clear the active choice if it used that key.",
)
VIDEO_SAVE_SERVER = MethodContract(
    "video.save_server",
    VideoSaveServerParams,
    VideoKeyResult,
    "Verify a local OpenAI-compatible vision model server and activate it for offline video"
    " understanding.",
)
VIDEO_REMOVE_SERVER = MethodContract(
    "video.remove_server",
    VideoRemoveServerParams,
    VideoView,
    "Forget the configured local video model server.",
)

VIDEO_METHODS = (
    VIDEO_GET,
    VIDEO_CHOOSE,
    VIDEO_SAVE_KEY,
    VIDEO_TEST_KEY,
    VIDEO_REMOVE_KEY,
    VIDEO_SAVE_SERVER,
    VIDEO_REMOVE_SERVER,
)
