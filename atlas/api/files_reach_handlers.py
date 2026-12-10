"""Settings › Auto-review › Files on this computer over /ws (`FILES_REACH_ANSWERS`): reads and
saves `files.whole_disk` in config.yaml on self-hosted Windows and Linux engines."""

from __future__ import annotations

import platform
import sys
from typing import TYPE_CHECKING

from atlas import config, files_computer
from atlas.api.contracts.files_reach import (
    FilesReach,
    FilesReachGetParams,
    FilesReachSetParams,
)
from atlas.api.contracts.registry_files_reach import FILES_REACH_GET, FILES_REACH_SET
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.devices import local_folders

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def _get_files_reach(_connection: RpcConnection, _: FilesReachGetParams) -> FilesReach:
    return _now()


async def _set_files_reach(_connection: RpcConnection, params: FilesReachSetParams) -> FilesReach:
    if not local_folders.owns_files_here(sys.platform):
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Whole-disk chat file reach is only available on a self-hosted Windows or Linux"
            " computer.",
        )
    config.save_files_whole_disk(params.whole_disk)
    return _now()


def _now() -> FilesReach:
    available = local_folders.owns_files_here(sys.platform)
    if not available:
        return FilesReach(available=False, whole_disk=False, computer=None)
    said = local_folders.computer_platform(sys.platform, platform.release())
    return FilesReach(
        available=True,
        whole_disk=local_folders.whole_disk_enabled(),
        computer=files_computer.of(said),
    )


FILES_REACH_ANSWERS = (
    answered_by(FILES_REACH_GET, _get_files_reach),
    answered_by(FILES_REACH_SET, _set_files_reach),
)
