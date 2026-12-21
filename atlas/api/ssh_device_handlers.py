"""WebSocket RPC handlers for Atlas Code connected machines and SSH hosts (`code_device.*`)."""

from __future__ import annotations

import asyncio
import shlex
import sys
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from atlas import profile_tokens, ssh_hosts
from atlas.api.contracts.code_devices import (
    CodeDeviceConnectSshParams,
    CodeDeviceConnectSshResult,
    CodeDeviceCreateNodeCommandParams,
    CodeDeviceCreateNodeCommandResult,
    CodeDeviceDisconnectSshParams,
    CodeDeviceDisconnectSshResult,
    CodeDeviceEntry,
    CodeDeviceKind,
    CodeDeviceListParams,
    CodeDeviceListResult,
    SshHostEntry,
)
from atlas.api.contracts.device import DevicePlatform
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.api.ssh_nodes import SshConnectError, SshConnectOptions, SshHostValidationError
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.store import devices as stored_devices

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection

_DEFAULT_ENGINE_PORT = 8700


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


def _engine_port(public_url: str) -> int:
    try:
        port = urlsplit(public_url).port
    except ValueError:
        return _DEFAULT_ENGINE_PORT
    return port if port is not None else _DEFAULT_ENGINE_PORT


async def _list_devices(
    connection: RpcConnection, _params: CodeDeviceListParams
) -> CodeDeviceListResult:
    """List this computer, connected/remembered Atlas Code machines, and SSH config hosts."""
    ssh_nodes = connection.accounts.ssh_nodes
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
        managed_host = ssh_nodes.host_for_device(live.device_id) if ssh_nodes else None
        kind: CodeDeviceKind = (
            "ssh" if managed_host is not None else ("node" if live.kind == "node" else "desktop")
        )
        entries.append(
            CodeDeviceEntry(
                device_id=live.device_id,
                name=live.name,
                platform=_coerce_platform(live.platform),
                kind=kind,
                online=True,
                ssh_host=managed_host,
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

    parsed_hosts = await asyncio.to_thread(ssh_hosts.parse_ssh_config)
    ssh_entries: list[SshHostEntry] = []
    for cfg in parsed_hosts:
        if ssh_nodes is not None:
            status, dev_id, err = ssh_nodes.status_for_host(cfg.alias, connection.devices)
        else:
            status, dev_id, err = "available", None, None
        ssh_entries.append(
            SshHostEntry(
                alias=cfg.alias,
                hostname=cfg.hostname,
                user=cfg.user,
                port=cfg.port,
                proxy_jump=cfg.proxy_jump,
                connected=status == "connected",
                device_id=dev_id,
                status=status,
                error=err,
            )
        )

    return CodeDeviceListResult(
        devices=entries,
        ssh_hosts=ssh_entries,
        manual_command="atlas connect --new --name <machine> --ssh",
    )


async def connect_ssh(
    connection: RpcConnection, params: CodeDeviceConnectSshParams
) -> CodeDeviceConnectSshResult:
    """Connect an SSH host via a managed reverse tunnel and headless `atlas node` worker."""
    ssh_nodes = connection.accounts.ssh_nodes
    if ssh_nodes is None:
        raise RpcError(RpcErrorCode.UNAVAILABLE, "SSH node manager is not configured.")
    options = SshConnectOptions(
        name=params.name,
        remote_atlas=params.remote_atlas,
        engine_port=_engine_port(connection.public_url),
    )
    try:
        connected = await ssh_nodes.connect(params.host, connection.devices, options)
    except SshHostValidationError as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from None
    except SshConnectError as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from None

    live = next(
        (
            d
            for d in connection.devices.connected_code_devices()
            if d.device_id == connected.device_id
        ),
        None,
    )
    platform = _coerce_platform(live.platform) if live is not None else "linux"
    display_name = live.name if live is not None else connected.name
    return CodeDeviceConnectSshResult(
        device=CodeDeviceEntry(
            device_id=connected.device_id,
            name=display_name,
            platform=platform,
            kind="ssh",
            online=True,
            ssh_host=connected.host,
        )
    )


async def disconnect_ssh(
    connection: RpcConnection, params: CodeDeviceDisconnectSshParams
) -> CodeDeviceDisconnectSshResult:
    """Disconnect a managed SSH tunnel and stop its remote `atlas node` worker."""
    if params.host is None and params.device_id is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Provide host or device_id to disconnect.")
    ssh_nodes = connection.accounts.ssh_nodes
    if ssh_nodes is None:
        return CodeDeviceDisconnectSshResult(disconnected=False)
    stopped = await ssh_nodes.disconnect(host=params.host, device_id=params.device_id)
    return CodeDeviceDisconnectSshResult(disconnected=stopped)


async def create_node_command(
    connection: RpcConnection, params: CodeDeviceCreateNodeCommandParams
) -> CodeDeviceCreateNodeCommandResult:
    """Mint a dedicated per-device token and return a copyable `atlas node` command."""
    label = params.name.strip()
    if not label:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Machine name cannot be empty.")
    record, raw_token = profile_tokens.create_device_token(label)
    port = _engine_port(connection.public_url)
    if params.ssh_tunnel:
        server_url = f"http://127.0.0.1:{port}"
        tunnel_hint = f"ssh -N -R {port}:127.0.0.1:{port} <remote-host>"
        node_cmd = (
            f"printf '%s\\n' {shlex.quote(raw_token)} | "
            f"atlas node --server {shlex.quote(server_url)}"
            f" --token-stdin --name {shlex.quote(label)}"
        )
        command = f"# On this computer, open a reverse tunnel:\n# {tunnel_hint}\n{node_cmd}"
    else:
        server_url = connection.public_url.rstrip("/")
        command = (
            f"printf '%s\\n' {shlex.quote(raw_token)} | "
            f"atlas node --server {shlex.quote(server_url)}"
            f" --token-stdin --name {shlex.quote(label)}"
        )
    return CodeDeviceCreateNodeCommandResult(
        command=command,
        token_id=record.id,
        server_url=server_url,
    )


CODE_DEVICE_ANSWERS = (
    rpc(
        "code_device.list",
        _list_devices,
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
