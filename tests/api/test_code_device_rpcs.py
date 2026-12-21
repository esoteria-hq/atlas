"""Tests for `code_device.*` WebSocket RPCs and `SshNodeManager` lifecycle."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shlex
import socket
import stat
import sys
import time
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Any, cast

import pytest
import uvicorn
from fastapi.testclient import TestClient

from atlas import profile_tokens, ssh_hosts
from atlas.api import auth
from atlas.api.app import create_app
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.ssh_nodes import SshConnectError, SshConnectOptions, SshNodeManager
from atlas.devices.devices import Devices
from atlas.ssh_hosts import SshHostConfig
from tests.api.fake_mac import mac_on_the_line
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio


def _write_fake_ssh(
    script_path: Path,
    *,
    server_url: str,
    record_file: Path,
    fail_with: str | None = None,
) -> Path:
    """Create a local executable fake `ssh` script that records argv+stdin and either fails
    immediately or connects a real `atlas node` to `server_url` using the token read from stdin."""
    if fail_with is not None:
        body = (
            f"#!{sys.executable}\n"
            "import json, sys\n"
            "token = sys.stdin.readline().strip()\n"
            f"open({str(record_file)!r}, 'w').write("
            "json.dumps({'argv': sys.argv[1:], 'token': token}))\n"
            f"sys.stderr.write({fail_with!r} + '\\n')\n"
            "sys.exit(255)\n"
        )
    else:
        body = (
            f"#!{sys.executable}\n"
            "import asyncio, json, shlex, sys\n"
            "from atlas.node.worker import NodeConfig, run_node\n"
            "token = sys.stdin.readline().strip()\n"
            f"open({str(record_file)!r}, 'w').write("
            "json.dumps({'argv': sys.argv[1:], 'token': token}))\n"
            "remote_cmd = sys.argv[-1]\n"
            "parts = shlex.split(remote_cmd)\n"
            "dev_id = parts[parts.index('--device-id') + 1]\n"
            "name = parts[parts.index('--name') + 1]\n"
            f"cfg = NodeConfig(server_url={server_url!r}, token=token, "
            "device_id=dev_id, name=name, once=True)\n"
            "asyncio.run(run_node(cfg))\n"
        )
    script_path.write_text(body, encoding="utf-8")
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def _extract_devices(app: Any) -> Devices:
    for route in app.routes:
        endpoint = getattr(route, "endpoint", None)
        if endpoint is None or getattr(endpoint, "__name__", "") != "device_line":
            continue
        for cell in endpoint.__closure__ or ():
            val = cell.cell_contents
            if isinstance(val, Devices):
                return val
    raise AssertionError("Could not locate Devices on FastAPI app")


class _NoSignalServer(uvicorn.Server):
    def install_signal_handlers(self) -> None:
        return None


@contextlib.asynccontextmanager
async def _loopback_server(
    fake_openai: FakeOpenAI,
) -> AsyncGenerator[tuple[str, int, Devices, Any]]:
    app = create_app(openai=fake_openai.client())
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.listen(16)
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = _NoSignalServer(config)
    serve_task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        deadline = time.monotonic() + HANG_GUARD
        while not server.started:
            assert time.monotonic() < deadline, "loopback server did not start"
            await asyncio.sleep(0.02)
        yield f"http://127.0.0.1:{port}", port, _extract_devices(app), app
    finally:
        server.should_exit = True
        await asyncio.wait_for(serve_task, timeout=HANG_GUARD)
        sock.close()


def test_code_device_list_and_create_node_command(
    client: TestClient,
    rpc: Rpc,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _fake_hosts(_path: Path | None = None) -> list[SshHostConfig]:
        return [
            SshHostConfig(
                alias="gpu-box",
                hostname="10.0.0.5",
                user="ubuntu",
                port=2222,
                proxy_jump="bastion",
            )
        ]

    monkeypatch.setattr(ssh_hosts, "parse_ssh_config", _fake_hosts)

    with mac_on_the_line(client, "mac_commands", device_id="mac-dev-1"):
        listed = rpc.call("code_device.list", {})
        devices = listed["devices"]
        assert devices[0]["kind"] == "local"
        assert devices[0]["device_id"] is None
        assert any(
            d["device_id"] == "mac-dev-1" and d["kind"] == "desktop" and d["online"] is True
            for d in devices
        )
        assert listed["ssh_hosts"] == [
            {
                "alias": "gpu-box",
                "hostname": "10.0.0.5",
                "user": "ubuntu",
                "port": 2222,
                "proxy_jump": "bastion",
                "connected": False,
                "device_id": None,
                "status": "available",
                "error": None,
            }
        ]

    # create_node_command mints a valid per-device token and never writes plaintext to ATLAS_HOME.
    direct = rpc.call("code_device.create_node_command", {"name": "Build Server"})
    assert direct["token_id"]
    assert "--token-stdin" in direct["command"]
    assert "atlas node --server" in direct["command"]
    assert "--name 'Build Server'" in direct["command"]
    # Extract minted token and confirm it authenticates and isn't stored in plaintext.
    tokens = shlex.split(direct["command"])
    raw_token = tokens[2]
    assert auth.is_profile_token(raw_token)
    for file in isolated_home.rglob("*"):
        if file.is_file():
            assert raw_token.encode() not in file.read_bytes()

    tunneled = rpc.call(
        "code_device.create_node_command", {"name": "Private GPU", "ssh_tunnel": True}
    )
    assert "ssh -N -R " in tunneled["command"]
    assert "http://127.0.0.1:" in tunneled["server_url"]


def test_code_device_connect_ssh_validates_host_and_disconnect_params(rpc: Rpc) -> None:
    for bad_host in ("-oProxyCommand=evil", "host with space", "box;rm -rf /", "a|b", "host\nnext"):
        with pytest.raises(RpcError) as err:
            rpc.call("code_device.connect_ssh", {"host": bad_host})
        assert err.value.code == RpcErrorCode.INVALID_PARAMS

    with pytest.raises(RpcError) as missing:
        rpc.call("code_device.disconnect_ssh", {})
    assert missing.value.code == RpcErrorCode.INVALID_PARAMS

    not_active = rpc.call("code_device.disconnect_ssh", {"host": "unknown-box"})
    assert not_active == {"disconnected": False}


def _assert_ssh_invocation(recorded: dict[str, Any], port: int) -> str:
    argv: list[str] = recorded["argv"]
    stdin_token: str = recorded["token"]
    assert stdin_token
    assert all(stdin_token not in arg for arg in argv)
    assert "-T" in argv
    assert "BatchMode=yes" in argv
    assert "ExitOnForwardFailure=yes" in argv
    assert any(arg.endswith(f":127.0.0.1:{port}") for arg in argv)
    dash_idx = argv.index("--")
    assert argv[dash_idx + 1] == "gpu-box"
    assert "/opt/atlas/bin/atlas node" in argv[dash_idx + 2]
    assert "--token-stdin" in argv[dash_idx + 2]
    return stdin_token


async def _rpc_over_ws(ws: Any, req_id: int, method: str, params: dict[str, Any]) -> dict[str, Any]:
    await ws.send(json.dumps({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}))
    return cast(dict[str, Any], json.loads(await ws.recv())["result"])


async def test_ssh_node_manager_connect_stdin_token_disconnect_and_shutdown(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fake_openai: FakeOpenAI,
) -> None:
    import websockets

    auth.save_token("primary-token")
    record_file = tmp_path / "ssh-invocation.json"

    async with _loopback_server(fake_openai) as (server_url, port, devices, app):
        fake_ssh = _write_fake_ssh(
            tmp_path / "fake-ssh", server_url=server_url, record_file=record_file
        )
        manager: SshNodeManager = app.state.ssh_nodes
        monkeypatch.setattr(manager, "_ssh_binary", str(fake_ssh))

        def _fake_hosts(_path: Path | None = None) -> list[SshHostConfig]:
            return [SshHostConfig(alias="gpu-box", hostname="10.0.0.99", user="root")]

        monkeypatch.setattr(ssh_hosts, "parse_ssh_config", _fake_hosts)
        monkeypatch.setenv("OPENAI_API_KEY", "sk-must-never-leak-to-ssh")

        ws_url = f"ws://127.0.0.1:{port}/ws"
        async with websockets.connect(
            ws_url, additional_headers={"Authorization": "Bearer primary-token"}
        ) as ws:
            conn_res = await _rpc_over_ws(
                ws,
                1,
                "code_device.connect_ssh",
                {"host": "gpu-box", "name": "GPU Cluster", "remote_atlas": "/opt/atlas/bin/atlas"},
            )
            device_entry = conn_res["device"]
            device_id = device_entry["device_id"]
            assert device_entry["kind"] == "ssh"
            assert device_entry["ssh_host"] == "gpu-box"
            assert device_entry["online"] is True
            assert device_id in devices.on_line()
            assert manager.host_for_device(device_id) == "gpu-box"

            stdin_token = _assert_ssh_invocation(
                json.loads(record_file.read_text(encoding="utf-8")), port
            )

            listed = await _rpc_over_ws(ws, 2, "code_device.list", {})
            ssh_dev = next(d for d in listed["devices"] if d["device_id"] == device_id)
            assert ssh_dev["kind"] == "ssh" and ssh_dev["online"] is True
            assert listed["ssh_hosts"][0]["connected"] is True
            assert listed["ssh_hosts"][0]["device_id"] == device_id

            disc = await _rpc_over_ws(ws, 3, "code_device.disconnect_ssh", {"host": "gpu-box"})
            assert disc == {"disconnected": True}

        assert not auth.is_profile_token(stdin_token)

        connected2 = await manager.connect(
            "gpu-box", devices, SshConnectOptions(engine_port=port, within_s=15.0)
        )
        tunnel_pid = manager._by_host["gpu-box"].proc.pid  # pyright: ignore[reportPrivateUsage] - inspect child pid to assert no orphan survives shutdown
        token2_id = connected2.token_id

    with pytest.raises(ProcessLookupError):
        os.kill(tunnel_pid, 0)
    assert not any(t.id == token2_id for t in profile_tokens.list_device_tokens())


async def test_ssh_node_manager_early_exit_surfaces_stderr_and_revokes_token(
    tmp_path: Path,
    fake_openai: FakeOpenAI,
) -> None:
    auth.save_token("primary-token")
    record_file = tmp_path / "fail-invocation.json"
    fake_ssh = _write_fake_ssh(
        tmp_path / "fake-ssh-fail",
        server_url="http://127.0.0.1:1",
        record_file=record_file,
        fail_with="Permission denied (publickey).",
    )
    manager = SshNodeManager(ssh_binary=str(fake_ssh))
    async with _loopback_server(fake_openai) as (_url, port, devices, _app):
        with pytest.raises(SshConnectError, match=r"Permission denied \(publickey\)"):
            await manager.connect("bad-auth-box", devices, SshConnectOptions(engine_port=port))

        assert manager.status_for_host("bad-auth-box", devices)[0] == "error"
        assert profile_tokens.list_device_tokens() == []
