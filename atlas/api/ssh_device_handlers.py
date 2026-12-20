"""WebSocket RPC handlers for Atlas Code connected machines and SSH hosts (`code_device.*`)."""

from __future__ import annotations

import sys
from typing import TYPE_CHECKING

from atlas.api.contracts.code_devices import (
    CodeDeviceConnectSshParams,
    CodeDeviceConnectSshResult,
    CodeDeviceCreateNodeCommandParams,
    CodeDeviceCreateNodeCommandResult,
    CodeDeviceDisconnectSshParams,
    CodeDeviceDisconnectSshResult,
    CodeDeviceEntry,
    CodeDeviceListParams,
    CodeDeviceListResult,
)
from atlas.api.contracts.device import DevicePlatform
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.store import devices as stored_devices

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def _local_platform() -> DevicePlatform:
    if sys.platform == "darwin":
        return "macos"
    if sys.platform == "win32":
        return "windows"
    return "linux"


def _coerce_platform(raw: str) -> DevicePlatform:
    if raw == "macos":
        return "macos"
    if raw == "windows":
        return "windows"
    return "linux"


async def list_devices(
    connection: RpcConnection, _params: CodeDeviceListParams
) -> CodeDeviceListResult:
    """List this computer, connected/remembered Atlas Code machines, and SSH config hosts."""
    entries: list[CodeDeviceEntry] = [
        CodeDeviceEntry(
            device_id=None,
            name="This computer",
            platform=_local_platform(),
            kind="local",
            online=True,
        )
    ]
    seen_ids: set[str] = set()
    for live in connection.devices.connected_code_devices():
        seen_ids.add(live.device_id)
        entries.append(
            CodeDeviceEntry(
                device_id=live.device_id,
                name=live.name,
                platform=_coerce_platform(live.platform),
                kind="node" if live.kind == "node" else "desktop",
                online=True,
            )
        )
    for remembered in stored_devices.with_connector(connection.database, "mac_commands"):
        if remembered.id == ENGINE_DEVICE_ID or remembered.id in seen_ids:
            continue
        entries.append(
            CodeDeviceEntry(
                device_id=remembered.id,
                name=remembered.name,
                platform=_coerce_platform(remembered.platform),
                kind="node" if remembered.id.startswith("node-") else "desktop",
                online=False,
                last_seen=remembered.last_seen,
            )
        )
    return CodeDeviceListResult(
        devices=entries,
        ssh_hosts=[],
        manual_command="atlas connect --new --name <machine> --ssh",
    )


async def connect_ssh(
    _connection: RpcConnection, _params: CodeDeviceConnectSshParams
) -> CodeDeviceConnectSshResult:
    """Connect an SSH host via a managed reverse tunnel and headless `atlas node` worker."""
    raise RpcError(RpcErrorCode.INTERNAL_ERROR, "SSH node connection is not yet wired.")


async def disconnect_ssh(
    _connection: RpcConnection, _params: CodeDeviceDisconnectSshParams
) -> CodeDeviceDisconnectSshResult:
    """Disconnect a managed SSH tunnel and stop its remote `atlas node` worker."""
    return CodeDeviceDisconnectSshResult(disconnected=False)


async def create_node_command(
    _connection: RpcConnection, _params: CodeDeviceCreateNodeCommandParams
) -> CodeDeviceCreateNodeCommandResult:
    """Mint a dedicated per-device token and return a copyable `atlas node` command."""
    raise RpcError(RpcErrorCode.INTERNAL_ERROR, "Node command creation is not yet wired.")


CODE_DEVICE_ANSWERS = (
    rpc(
        "code_device.list",
        list_devices,
        "List this computer, connected/remembered Atlas Code devices, and SSH config hosts.",
    ),
    rpc(
        "code_device.connect_ssh",
        connect_ssh,
        "Connect an SSH host from ~/.ssh/config over a reverse tunnel with a headless atlas node.",
    ),
    rpc(
        "code_device.disconnect_ssh",
        disconnect_ssh,
        "Disconnect a managed SSH reverse tunnel and stop its remote atlas node worker.",
    ),
    rpc(
        "code_device.create_node_command",
        create_node_command,
        "Mint a per-device token and generate a copyable atlas node command for a remote machine.",
    ),
)
