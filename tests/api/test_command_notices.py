"""Following background commands (`command_notices.follow`): their receipts are read only while
the cloud computer is awake, so the engine's upkeep never wakes it or waits on it, and a read that
fails for one command leaves the others read."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing

import httpx
import pytest

from atlas.api import command_notices
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.machine_broker import Waking
from atlas.store import background_commands, sessions, tasks
from atlas.store.db import connect
from tests.fakes.fake_machine_broker import FakeMachineBroker

pytestmark = pytest.mark.anyio
NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _followed(database: sqlite3.Connection, *commands: str) -> None:
    sessions.create_session(database, "chat", source="chat", model="", now=NOW)
    message = sessions.add_message(database, "chat", sessions.Message("user", "Build"), now=NOW)
    task = tasks.begin(
        database,
        session_id="chat",
        message_id=message,
        instruction="Build",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )
    for command in commands:
        background_commands.started(
            database, command, task.id, f"make {command}", None, give_up_at=NOW + 600, now=NOW
        )


def _computer(
    broker: FakeMachineBroker, respond: Callable[[httpx.Request], httpx.Response]
) -> CloudComputer:
    return CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(respond), waker=broker
    )


async def test_a_sleeping_cloud_computer_is_never_woken_to_follow_a_command(
    database: sqlite3.Connection,
) -> None:
    _followed(database, "build")
    broker = FakeMachineBroker()
    broker.state = Waking("sleeping")
    asked: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        return httpx.Response(200, json={"status": "ended", "exit_code": 0, "output": "done"})

    computer = _computer(broker, respond)
    try:
        await command_notices.follow(database, computer, NOW + 10)
    finally:
        await computer.aclose()

    assert broker.wakes == 0
    assert asked == []
    assert [each.command_id for each in background_commands.following(database)] == ["build"]


async def test_one_commands_failed_read_leaves_the_others_read(
    database: sqlite3.Connection,
) -> None:
    _followed(database, "broken", "build")

    def respond(request: httpx.Request) -> httpx.Response:
        if json.loads(request.content)["command_id"] == "broken":
            raise RuntimeError("a bug reading this one receipt")
        return httpx.Response(200, json={"status": "ended", "exit_code": 0, "output": "done"})

    broker = FakeMachineBroker()
    computer = _computer(broker, respond)
    try:
        await command_notices.follow(database, computer, NOW + 10)
    finally:
        await computer.aclose()

    assert broker.wakes == 0
    assert [each.command_id for each in background_commands.following(database)] == ["broken"]
    [news] = background_commands.take_news(database, tasks.list_tasks(database)[0].id)
    assert (news.command_id, (news.outcome or {}).get("status")) == ("build", "ended")
