"""Following background commands (`command_notices.CommandFollower`)."""

import json
import sqlite3
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing
from itertools import pairwise

import httpx
import pytest

from atlas.api import command_notices
from atlas.api.command_notices import CommandFollower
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
        await CommandFollower(database).look(computer, NOW + 10, slowest=10.0)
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
        await CommandFollower(database).look(computer, NOW + 10, slowest=10.0)
    finally:
        await computer.aclose()

    assert broker.wakes == 0
    assert [each.command_id for each in background_commands.following(database)] == ["broken"]
    [news] = background_commands.take_news(database, tasks.list_tasks(database)[0].id)
    assert (news.command_id, (news.outcome or {}).get("status")) == ("build", "ended")


class _Followed:
    """A follower whose looks come when it asks for them, on a clock that moves only with them."""

    def __init__(
        self, database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch, *, older: bool = False
    ) -> None:
        self.at = 0.0
        self.on_ask: Callable[[], None] = lambda: None
        self._older = older
        self.asked: list[tuple[float, str, bool]] = []
        self.answers: dict[str, httpx.Response] = {}
        self._database = database
        self._follower = CommandFollower(database)
        self._computer = _computer(FakeMachineBroker(), self._respond)
        monkeypatch.setattr(command_notices.time, "monotonic", lambda: self.at)

    def _respond(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.asked.append((self.at, body["command_id"], "include_output" in body))
        self.on_ask()
        if self._older and "include_output" in body:
            refused = {"type": "extra_forbidden", "loc": ["body", "include_output"]}
            return httpx.Response(422, json={"detail": [refused]})
        return self.answers.get(
            body["command_id"], httpx.Response(200, json={"status": "running", "output": ""})
        )

    def reads(self, command: str) -> list[float]:
        return [at for at, asked, _ in self.asked if asked == command]

    def told(self) -> list[tuple[str, object]]:
        """What the task is told now, each command with how it ended."""
        [task] = tasks.list_tasks(self._database)
        news = background_commands.take_news(self._database, task.id)
        return [(each.command_id, (each.outcome or {}).get("status")) for each in news]

    async def look(self) -> float:
        """One look now; seconds until the next."""
        await self._follower.look(self._computer, NOW + self.at, slowest=10.0)
        return self._follower.next_look(slowest=10.0)

    async def run(self, until: float) -> None:
        while self.at < until:
            self.at += await self.look()


async def test_a_command_is_read_less_often_the_longer_it_has_run(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "build")
    followed = _Followed(database, monkeypatch)

    await followed.run(until=590)

    reads = followed.reads("build")
    gaps = [(at, later - at) for at, later in pairwise(reads)]
    assert reads[0] == 0
    assert all(gap <= min(10.0, max(0.5, at * 0.02)) + 0.1 for at, gap in gaps)
    assert all(gap >= min(10.0, max(0.5, at * 0.02)) - 0.001 for at, gap in gaps)
    assert len(reads) < 220


async def test_a_failing_read_is_asked_as_rarely_as_before_and_slows_no_other(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "broken", "build")
    followed = _Followed(database, monkeypatch)
    followed.answers["broken"] = httpx.Response(503, json={"error": "Receipt unavailable"})

    await followed.run(until=20)

    assert followed.reads("broken") == pytest.approx([0, 10], abs=0.2)
    assert len(followed.reads("build")) == pytest.approx(40, abs=1)


async def test_a_look_brought_forward_by_other_work_asks_nothing_early(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "build")
    followed = _Followed(database, monkeypatch)

    for _ in range(20):
        await followed.look()

    assert followed.reads("build") == [0]


async def test_an_older_cloud_computer_is_asked_again_without_the_field_it_refuses(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "build")
    followed = _Followed(database, monkeypatch, older=True)

    await followed.run(until=1)

    assert [leaves_out for _, _, leaves_out in followed.asked] == [True, False, False]
    assert followed.told() == []


@pytest.mark.parametrize(
    ("other_reader", "told"),
    [(background_commands.observed, [("build", "completed")]), (background_commands.heard, [])],
)
async def test_an_end_another_reader_saw_first_is_told_once_and_never_after_a_restart(
    database: sqlite3.Connection,
    monkeypatch: pytest.MonkeyPatch,
    other_reader: Callable[[sqlite3.Connection, str, Mapping[str, object]], None],
    told: list[tuple[str, object]],
) -> None:
    _followed(database, "build")
    receipt = {"status": "completed", "exit_code": 0, "output": "done"}
    followed = _Followed(database, monkeypatch)
    followed.answers["build"] = httpx.Response(200, json=receipt)
    followed.on_ask = lambda: other_reader(database, "build", receipt)

    await followed.look()

    assert followed.reads("build") == [0]
    assert followed.told() == told
    restarted = _Followed(database, monkeypatch)
    await restarted.look()
    assert restarted.asked == []
    assert restarted.told() == []


async def test_a_stop_while_the_receipt_is_read_leaves_nothing_to_tell(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "build")
    followed = _Followed(database, monkeypatch)
    [task] = tasks.list_tasks(database)
    followed.on_ask = lambda: background_commands.drop(database, [task.id])
    followed.answers["build"] = httpx.Response(
        200, json={"status": "completed", "exit_code": 0, "output": "done"}
    )

    await followed.look()

    assert followed.told() == []
    assert background_commands.following(database) == []


async def test_a_command_past_its_time_limit_is_given_up_once_without_another_read(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _followed(database, "build")
    followed = _Followed(database, monkeypatch)

    await followed.run(until=620)

    assert max(followed.reads("build")) < 600
    assert followed.told() == [("build", "unknown")]
    assert followed.told() == []


async def test_nothing_followed_asks_nothing_and_looks_as_rarely_as_before(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    followed = _Followed(database, monkeypatch)

    assert await followed.look() == 10.0
    assert followed.asked == []
