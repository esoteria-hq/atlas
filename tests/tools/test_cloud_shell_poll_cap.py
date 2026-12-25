"""Cloud-computer `Shell` and `AwaitShell` cap any single blocking wait slice at 240 seconds
so the provider's five-minute prompt cache stays warm, leaving long-running commands alive in the
background with their handle and clear guidance to poll again."""

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from itertools import accumulate

import pytest

from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.store import sessions, tasks
from atlas.store.db import connect
from atlas.tools import shell as shell_tools
from atlas.tools.registry import ToolContext, definitions
from atlas.tools.tool_context import RunContext, ServiceContext
from tests.api.cloud_computers import name_cloud_computer
from tests.fakes.fake_cloud_computer import ADDRESS, KEY, FakeCloudComputer


@pytest.fixture(autouse=True)
def cloud_computer_enabled() -> None:
    name_cloud_computer()


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


def _recording_providers() -> tuple[Providers, list[float]]:
    waits: list[float] = []

    async def record_wait(seconds: float) -> None:
        waits.append(seconds)

    return Providers(wait=record_wait), waits


def _task_context(
    database: sqlite3.Connection,
    fake: FakeCloudComputer,
    *,
    with_task: bool = True,
    call_id: str = "call-1",
    providers: Providers | None = None,
) -> ToolContext:
    session_id = "poll-cap-session"
    task: tasks.Task | None = None
    if with_task:
        sessions.create_session(database, session_id, source="chat", model="claude", now=1.0)
        message_id = sessions.add_message(
            database, session_id, sessions.Message("user", "Run long build"), now=1.0
        )
        task = tasks.begin(
            database,
            session_id=session_id,
            message_id=message_id,
            instruction="Run long build",
            trigger="chat",
            toolset="chat",
            owner="atlas",
            now=1.0,
        )
    client = CloudComputer(ADDRESS, KEY, transport=fake, wait=fake.wait)
    return ToolContext(
        session_id,
        MemoryStore(),
        database,
        clock=lambda: datetime.fromtimestamp(10.0, tz=UTC),
        services=ServiceContext(cloud_computer=client, providers=providers),
        run_state=RunContext(trigger="chat", task=task, tool_call_id=call_id),
    )


def _patch_shell_clock(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    now = 1_000.0
    sleeps: list[float] = []

    def fake_monotonic() -> float:
        return now

    async def fake_sleep(seconds: float) -> None:
        nonlocal now
        sleeps.append(seconds)
        now += seconds

    monkeypatch.setattr(shell_tools.time, "monotonic", fake_monotonic)
    monkeypatch.setattr(shell_tools.asyncio, "sleep", fake_sleep)
    return sleeps


def test_shell_and_await_shell_schemas_advertise_240s_blocking_cap() -> None:
    tools_by_name = {tool["name"]: tool for tool in definitions("child")}
    shell_schema = tools_by_name["Shell"]
    await_schema = tools_by_name["AwaitShell"]

    shell_block = shell_schema["parameters"]["properties"]["block_until_ms"]
    await_block = await_schema["parameters"]["properties"]["block_until_ms"]

    assert shell_tools.MAX_BLOCKING_WAIT_SECONDS == 240
    assert shell_block["maximum"] == 240_000
    assert await_block["maximum"] == 240_000
    assert "780000" not in shell_block["description"]
    assert "13 minutes" not in shell_block["description"]
    assert "240" in shell_block["description"]
    assert "7140000" not in await_block["description"]
    assert "119 minutes" not in await_block["description"]
    assert "240" in await_block["description"]
    assert "1200s+" not in await_schema["description"]
    assert "270s" not in await_schema["description"]


def test_shell_caps_blocking_wait_at_240s_and_moves_command_to_background_without_killing(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCloudComputer()
    fake.background_command("python3 train.py", output="epoch 1\n")
    sleeps = _patch_shell_clock(monkeypatch)
    context = _task_context(database, fake)

    raw = asyncio.run(
        shell_tools.shell({"command": "python3 train.py", "block_until_ms": 780_000}, context)
    )
    result = json.loads(raw)

    assert sum(sleeps) == pytest.approx(240.0)
    assert result["status"] == "running"
    assert result["finished"] is False
    assert result["exit_code"] is None
    assert result["output"] == "epoch 1\n"
    assert isinstance(result["shell_id"], str) and len(result["shell_id"]) == 64
    assert "240 s" in result["message"]
    assert "AwaitShell" in result["message"]
    [start] = [r for r in fake.asked() if r.path == "/terminal/start"]
    assert start.body["timeout"] == 3600
    assert [r for r in fake.asked() if r.path == "/terminal/stop"] == []
    followed = database.execute(
        "SELECT command FROM background_commands WHERE command_id=?",
        (result["shell_id"],),
    ).fetchall()
    assert followed == [("python3 train.py",)]


def test_shell_looks_soon_for_a_quick_command_and_every_half_second_for_a_long_one(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeCloudComputer()
    fake.background_command("make test", output="running\n")
    sleeps = _patch_shell_clock(monkeypatch)

    asyncio.run(
        shell_tools.shell(
            {"command": "make test", "block_until_ms": 3_000}, _task_context(database, fake)
        )
    )

    looked_at = [round(at, 2) for at in accumulate(sleeps)]
    assert looked_at == [0.02, 0.06, 0.14, 0.3, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0]


def test_shell_without_task_caps_foreground_wait_at_240s(database: sqlite3.Connection) -> None:
    fake = FakeCloudComputer()
    fake.command_containing("make build", output="ok\n", exit_code=0)
    context = _task_context(database, fake, with_task=False)

    raw = asyncio.run(
        shell_tools.shell({"command": "make build", "block_until_ms": 780_000}, context)
    )
    result = json.loads(raw)

    assert result["exit_code"] == 0
    [run_req] = [r for r in fake.asked() if r.path == "/terminal/run"]
    assert run_req.body["timeout"] == 240


def test_await_shell_with_shell_id_caps_blocking_wait_at_240s_and_tells_caller_to_poll_again(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell_tools, "_FIRST_WORDS", 0)
    fake = FakeCloudComputer()
    fake.background_command("pytest -n auto", output="collecting...\n")
    providers, waits = _recording_providers()
    context = _task_context(database, fake, providers=providers)

    async def _run() -> tuple[str, dict[str, object]]:
        started = json.loads(
            await shell_tools.shell({"command": "pytest -n auto", "block_until_ms": 0}, context)
        )
        sid = str(started["shell_id"])
        waited = json.loads(
            await shell_tools.await_shell({"shell_id": sid, "block_until_ms": 7_140_000}, context)
        )
        return sid, waited

    shell_id, result = asyncio.run(_run())

    assert 0 < sum(waits) <= 240.0
    assert result["shell_id"] == shell_id
    assert result["status"] == "running"
    assert result["finished"] is False
    assert result["exit_code"] is None
    assert "AwaitShell" in str(result["message"])
    assert shell_id in str(result["message"])
    assert "240 s" in str(result["message"])
    assert [r for r in fake.asked() if r.path == "/terminal/stop"] == []


def test_await_shell_without_shell_id_caps_sleep_at_240s(database: sqlite3.Connection) -> None:
    fake = FakeCloudComputer()
    providers, waits = _recording_providers()
    context = _task_context(database, fake, providers=providers)

    raw = asyncio.run(shell_tools.await_shell({"block_until_ms": 7_140_000}, context))
    result = json.loads(raw)

    assert waits == [240.0]
    assert "240 s" in result["message"]
    assert "AwaitShell" in result["message"]


def test_shell_and_await_shell_preserve_shorter_wait_slices(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shell_tools, "_FIRST_WORDS", 0)
    fake = FakeCloudComputer()
    fake.background_command("make test", output="running\n")
    sleeps = _patch_shell_clock(monkeypatch)
    providers, waits = _recording_providers()
    context = _task_context(database, fake, providers=providers)

    async def _run() -> tuple[dict[str, object], dict[str, object], list[float], dict[str, object]]:
        moved = json.loads(
            await shell_tools.shell({"command": "make test", "block_until_ms": 5_000}, context)
        )
        shell_id = str(moved["shell_id"])
        polled = json.loads(
            await shell_tools.await_shell({"shell_id": shell_id, "block_until_ms": 5_000}, context)
        )
        polled_waits = list(waits)
        waits.clear()
        instant = json.loads(
            await shell_tools.await_shell({"shell_id": shell_id, "block_until_ms": 0}, context)
        )
        return moved, polled, polled_waits, instant

    _, polled, polled_waits, instant = asyncio.run(_run())

    assert sum(sleeps) == pytest.approx(5.0)
    assert sum(polled_waits) == pytest.approx(4.0)
    assert polled["status"] == "running"
    assert "5 s" in str(polled["message"])
    assert waits == []
    assert instant["status"] == "running"
    assert "message" not in instant
