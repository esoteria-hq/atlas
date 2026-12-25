"""A local MCP server and all it started end with the call, however the call or the engine ends."""

import asyncio
import os
import signal
import socket
import subprocess
import sys
from collections.abc import Coroutine
from pathlib import Path
from typing import Any

import pytest

from atlas import paths
from atlas.integrations import mcp_stdio
from atlas.integrations.errors import ProviderError
from tests.waits import quiet_for, until

# `npx` stands as a launcher in front of the server; this one passes no signal on, and may leave
# first. The server stays after its input closes, as one with an open timer or database pool does.
_LAUNCHER = """
import subprocess, sys
server = subprocess.Popen([sys.executable, *sys.argv[2:]])
if sys.argv[1] == "waits":
    server.wait()
"""
_SERVER = """
import json, signal, socket, sys
listening = socket.create_server(("127.0.0.1", 0))
with open(sys.argv[1], "a") as ports:
    ports.write(f"{listening.getsockname()[1]}\\n")
if "deaf" in sys.argv:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
def say(request, **answer):
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **answer}), flush=True)
for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    if method == "initialize" and "never-starts" not in sys.argv:
        say(request, result={"capabilities": {}})
    elif method == "tools/list":
        say(request, result={"tools": []})
    elif method == "tools/call" and request["params"]["name"] == "echo":
        say(request, result={"content": [{"type": "text", "text": "hello"}]})
    elif method == "tools/call" and request["params"]["name"] == "refuse":
        say(request, error={"code": 1, "message": "no"})
while True:
    listening.accept()
"""


class _Servers:
    """A launched server's command, and which of the servers started from it still run."""

    def __init__(self, folder: Path) -> None:
        self._launcher, self._server = folder / "launcher.py", folder / "server.py"
        self._launcher.write_text(_LAUNCHER)
        self._server.write_text(_SERVER)
        self._ports = folder / "ports"

    def args(self, *how: str, launcher: str = "waits") -> list[str]:
        return [str(self._launcher), launcher, str(self._server), str(self._ports), *how]

    def started(self) -> list[int]:
        return [int(p) for p in self._ports.read_text().split()] if self._ports.exists() else []

    def running(self) -> list[int]:
        return [port for port in self.started() if _listens(port)]

    def wait_until_gone(self) -> None:
        until(lambda: not self.running())

    def call(
        self, tool: str, *how: str, launcher: str = "waits"
    ) -> Coroutine[Any, Any, dict[str, Any]]:
        return mcp_stdio.call_tool_result(
            sys.executable, self.args(*how, launcher=launcher), {}, tool, {}, server="Notes"
        )


def _listens(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=5):
            return True
    except OSError:
        return False


@pytest.fixture
def servers(tmp_path: Path) -> _Servers:
    return _Servers(tmp_path)


@pytest.mark.parametrize("launcher", ["waits", "leaves first"])
@pytest.mark.parametrize("how", [(), ("deaf",)])
def test_none_is_left_after_an_answer(
    servers: _Servers, launcher: str, how: tuple[str, ...]
) -> None:
    result = asyncio.run(servers.call("echo", *how, launcher=launcher))

    assert result["content"][0]["text"] == "hello"
    servers.wait_until_gone()


def test_none_is_left_after_its_tools_are_listed(servers: _Servers) -> None:
    listing = mcp_stdio.list_tools(sys.executable, servers.args(), {}, server="Notes")

    assert asyncio.run(listing) == []
    servers.wait_until_gone()


def test_none_is_left_after_the_server_refuses(servers: _Servers) -> None:
    with pytest.raises(ProviderError, match="Notes refused: no"):
        asyncio.run(servers.call("refuse"))
    servers.wait_until_gone()


@pytest.mark.parametrize("how", [(), ("never-starts",)])
def test_none_is_left_after_a_call_that_runs_out_of_time(
    servers: _Servers, how: tuple[str, ...], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(mcp_stdio, "_TIMEOUT_SECONDS", 5.0)
    with pytest.raises(ProviderError, match="timed out while running hang"):
        asyncio.run(servers.call("hang", *how))
    servers.wait_until_gone()


@pytest.mark.parametrize("how", [("deaf",), ("deaf", "never-starts")])
@pytest.mark.parametrize("times", [1, 2])
def test_none_is_left_after_a_cancelled_call(
    servers: _Servers, how: tuple[str, ...], times: int
) -> None:
    async def cancelled() -> None:
        calling = asyncio.create_task(servers.call("hang", *how))
        await asyncio.to_thread(until, servers.running)
        for _ in range(times):
            calling.cancel()
            await asyncio.to_thread(quiet_for, 0.1, calling.done)
        with pytest.raises(asyncio.CancelledError):
            await calling

    asyncio.run(cancelled())
    servers.wait_until_gone()


def test_none_is_left_after_the_engine_is_killed(servers: _Servers, tmp_path: Path) -> None:
    engine = tmp_path / "engine.py"
    engine.write_text(
        "import asyncio, sys\n"
        "from atlas.integrations import mcp_stdio\n"
        "asyncio.run(mcp_stdio.call_tool_result("
        "sys.executable, sys.argv[1:], {}, 'hang', {}, server='Notes'))\n"
    )
    with subprocess.Popen(
        [sys.executable, str(engine), *servers.args("deaf")],
        env={
            **paths.program_environment(),
            "ATLAS_HOME": str(tmp_path / "atlas"),
            "PYTHONPATH": str(Path(__file__).resolve().parents[2]),
        },
    ) as running:
        until(servers.running)
        os.kill(running.pid, signal.SIGTERM if sys.platform == "win32" else signal.SIGKILL)
    servers.wait_until_gone()
