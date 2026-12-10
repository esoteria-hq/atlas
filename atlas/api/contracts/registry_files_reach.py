"""Settings › Auto-review › Files on this computer: RPC descriptors reading and toggling
whole-disk chat file reach on self-hosted Windows and Linux engines."""

from atlas.api.contracts.files_reach import (
    FilesReach,
    FilesReachGetParams,
    FilesReachSetParams,
)
from atlas.api.contracts.registry_types import MethodContract

FILES_REACH_GET = MethodContract(
    "files_reach.get",
    FilesReachGetParams,
    FilesReach,
    "Whether whole-disk chat file reach is available on this engine and currently switched on.",
)
FILES_REACH_SET = MethodContract(
    "files_reach.set",
    FilesReachSetParams,
    FilesReach,
    "Turn whole-disk chat file reach on or off on a self-hosted Windows or Linux engine.",
)

FILES_REACH_METHODS = (FILES_REACH_GET, FILES_REACH_SET)
