"""A chat's turn keeps a local MCP server for its next call. Nothing is ever asked twice, no state
passes to another chat, and a server that can't be kept is started for each call."""

import asyncio
import json
import random
import sys
from collections import Counter
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from atlas.integrations import mcp_stdio
from atlas.integrations.errors import ProviderError
from tests.waits import until

# Counts the calls of its own life, and logs each start and call by a clock all processes share, to
# a file of its own: on Windows two processes appending to one file garble it.
_SERVER = """
import json, os, sys, time
log, how = sys.argv[1], sys.argv[2:]
def note(*what):
    with open(f"{log}-{os.getpid()}", "a") as lines:
        lines.write(json.dumps([time.perf_counter_ns(), *what]) + "\\n")
def say(request, **answer):
    print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **answer}), flush=True)
note("start")
seen = 0
for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    if method == "initialize":
        say(request, result={"capabilities": {}})
    elif method == "tools/list":
        say(request, result={"tools": [{"name": f"tool_{seen}", "inputSchema": {}}]})
    elif method == "ping" and "no-ping" not in how:
        say(request, result={})
    elif method == "tools/call":
        seen += 1
        name, given = request["params"]["name"], request["params"]["arguments"]
        note("call", given.get("n"))
        if name == "die":
            sys.exit(3)
        if name == "refuse":
            say(request, error={"code": 1, "message": "no"})
            continue
        if name == "slow":
            time.sleep(0.3)
        if name == "chatty":
            sys.stderr.write("log\\n" * 300_000)
            for _ in range(200):
                print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message"}))
        if name == "hang":
            time.sleep(3600)
        text = json.dumps({"n": given.get("n"), "seen": seen, "who": os.environ.get("WHO")})
        say(request, result={"content": [{"type": "text", "text": text}]})
        if name == "answer-and-die":
            sys.exit(0)
if "leaves-slowly" in how:
    time.sleep(0.5)
note("end")
"""


class _Notes:
    def __init__(self, folder: Path) -> None:
        self._script, self._log = folder / "server.py", folder / "log"
        self._script.write_text(_SERVER)

    def args(self, *how: str) -> list[str]:
        return [str(self._script), str(self._log), *how]

    async def call(self, tool: str, n: int, *how: str, who: str = "me") -> dict[str, Any]:
        result = await mcp_stdio.call_tool_result(
            sys.executable, self.args(*how), {"WHO": who}, tool, {"n": n}, server="Notes"
        )
        answer = json.loads(result["content"][0]["text"])
        assert (answer["n"], answer["who"]) == (n, who)
        return answer

    def logged(self, *what: str) -> list[list[Any]]:
        logs = self._log.parent.glob(f"{self._log.name}-*")
        lines = [line for log in logs for line in log.read_text().splitlines()]
        return [each for each in sorted(map(json.loads, lines)) if each[1] in what]

    @property
    def starts(self) -> int:
        return len(self.logged("start"))

    @property
    def asked(self) -> list[int]:
        return [each[2] for each in self.logged("call")]


@pytest.fixture
def notes(tmp_path: Path) -> _Notes:
    return _Notes(tmp_path)


@asynccontextmanager
async def _turn(
    servers: mcp_stdio.KeptServers | None = None, chat: str = "chat"
) -> AsyncGenerator[mcp_stdio.KeptServers]:
    servers = servers or mcp_stdio.KeptServers()
    with mcp_stdio.keeping(servers, chat):
        yield servers
    await servers.turn_ended(chat)


def test_a_turn_starts_a_server_once_and_closes_it_as_it_ends(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            await mcp_stdio.list_tools(sys.executable, notes.args(), {"WHO": "me"}, server="Notes")
            assert [(await notes.call("echo", n))["seen"] for n in range(5)] == [1, 2, 3, 4, 5]
            assert notes.starts == 1
        assert notes.logged("end")

    asyncio.run(go())


def test_no_state_passes_to_another_chat_turn_or_call_outside_one(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn() as servers:
            assert (await notes.call("echo", 1))["seen"] == 1
            async with _turn(servers, "another chat"):
                assert (await notes.call("echo", 2))["seen"] == 1
            # Another chat's call closed this chat's idle server: only one of a command waits.
            assert (await notes.call("echo", 3))["seen"] == 1
        async with _turn(servers):
            assert (await notes.call("echo", 4))["seen"] == 1
        assert (await notes.call("echo", 5))["seen"] == 1
        assert (await notes.call("echo", 6))["seen"] == 1

    asyncio.run(go())
    assert notes.starts == 6


def test_a_changed_secret_starts_another_server(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            await notes.call("echo", 1, who="old")
            await notes.call("echo", 2, who="new")

    asyncio.run(go())
    assert notes.starts == 2


def test_a_removed_connection_closes_idle_servers(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn() as servers:
            await notes.call("echo", 1)
            await servers.close()
            assert notes.logged("end")
            assert (await notes.call("echo", 2))["seen"] == 1

    asyncio.run(go())


def test_a_server_unused_between_two_looks_is_closed(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn() as servers:
            await notes.call("echo", 1)
            await servers.close_unused()
            assert (await notes.call("echo", 2))["seen"] == 2
            await servers.close_unused()
            assert not notes.logged("end")
            await servers.close_unused()
            assert notes.logged("end")
            assert (await notes.call("echo", 3))["seen"] == 1

    asyncio.run(go())


def test_the_next_server_starts_once_the_last_one_left(notes: _Notes) -> None:
    async def go() -> None:
        servers = mcp_stdio.KeptServers()
        with mcp_stdio.keeping(servers, "chat"):
            await notes.call("echo", 1, "leaves-slowly")
        ending = asyncio.create_task(servers.turn_ended("chat"))
        await asyncio.sleep(0)
        async with _turn(servers):
            await notes.call("echo", 2, "leaves-slowly")
            with mcp_stdio.keeping(servers, None):
                await notes.call("echo", 3, "leaves-slowly")
        await ending

    asyncio.run(go())
    assert [each[1] for each in notes.logged("start", "end")] == ["start", "end"] * 3


def test_a_server_that_left_between_calls_is_started_again(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            for n in range(3):
                assert (await notes.call("answer-and-die", n))["seen"] == 1

    asyncio.run(go())
    assert notes.asked == [0, 1, 2]


def test_a_server_that_answers_no_ping_is_started_for_each_call(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            for n in range(3):
                assert (await notes.call("echo", n, "no-ping"))["seen"] == 1

    asyncio.run(go())
    assert (notes.starts, notes.asked) == (3, [0, 1, 2])


@pytest.mark.parametrize("tool", ["die", "refuse", "hang"])
def test_a_call_that_fails_is_never_sent_again(
    notes: _Notes, tool: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def go() -> None:
        async with _turn():
            await notes.call("echo", 1)
            if tool == "hang":
                monkeypatch.setattr(mcp_stdio, "_TIMEOUT_SECONDS", 1.0)
            with pytest.raises(ProviderError):
                await notes.call(tool, 2)
            monkeypatch.undo()
            assert (await notes.call("echo", 3))["seen"] == 1

    asyncio.run(go())
    assert notes.asked == [1, 2, 3]


def test_a_cancelled_calls_server_is_not_used_again(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            await notes.call("echo", 1)
            calling = asyncio.create_task(notes.call("hang", 2))
            await asyncio.to_thread(until, lambda: notes.asked == [1, 2])
            calling.cancel()
            with pytest.raises(asyncio.CancelledError):
                await calling
            assert (await notes.call("echo", 3))["seen"] == 1

    asyncio.run(go())


def test_calls_side_by_side_never_share_or_wait_for_a_server(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            await notes.call("echo", 0)
            await asyncio.gather(*(notes.call("slow", n) for n in range(1, 5)))
            await notes.call("echo", 5)

    asyncio.run(go())
    assert (notes.starts, sorted(notes.asked)) == (4, [0, 1, 2, 3, 4, 5])


def test_what_a_server_logs_never_blocks_a_later_call(notes: _Notes) -> None:
    async def go() -> None:
        async with _turn():
            assert [(await notes.call("chatty", n))["seen"] for n in range(8)] == [*range(1, 9)]

    asyncio.run(go())


@pytest.mark.parametrize("seed", range(6))
def test_any_mix_of_calls_answers_as_with_a_server_for_each(notes: _Notes, seed: int) -> None:
    """The same random calls, some side by side, in a run and outside one: the same answers and
    errors, and each call asked once."""
    tools = ["echo", "echo", "slow", "refuse", "die", "answer-and-die", "chatty"]
    chosen = random.Random(seed)
    groups = [[chosen.choice(tools) for _ in range(chosen.randint(1, 3))] for _ in range(6)]

    async def outcomes(first: int) -> list[str]:
        numbers, said = iter(range(first, first + 1000)), list[str]()

        async def one(tool: str, n: int) -> str:
            try:
                await notes.call(tool, n, who=str(n % 2))
            except ProviderError as error:
                return str(error)
            return "answered"

        for group in groups:
            said += await asyncio.gather(*(one(tool, next(numbers)) for tool in group))
        return said

    async def go() -> None:
        async with _turn():
            kept = await outcomes(0)
        assert kept == await outcomes(1000)

    asyncio.run(go())
    assert set(Counter(notes.asked).values()) == {1}
