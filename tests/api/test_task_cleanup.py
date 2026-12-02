"""Owed cloud Stops and the cleanups of deleted tasks share one wait for the cloud computer to
wake instead of knocking on a stopped machine every time, so a Forget everything never waits on a
switched-off machine. Any word that it is ready lets them go on the next pass: the owed Stops,
then the cleanups, each 8 at a time for as long as the pass's budget lasts on its own clock, and
only 8 cleanups on a delete of the user's own. None is tried forever: each Stop counts as use on
the machine and keeps it awake, so one it refuses is given up at once and one that keeps failing
otherwise after five tries, waiting longer between each."""

import asyncio
import sqlite3
from collections.abc import AsyncIterator, Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from atlas import config
from atlas.api.live_sessions import LiveSessions
from atlas.api.task_cleanup import Budget, forget_session, retry_cleanup, retry_revocations
from atlas.api.task_recovery import TaskRecovery
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Asker, ComputerUpdate
from atlas.integrations.machine_broker import Waking
from atlas.integrations.providers import Providers
from atlas.store import db, tasks
from atlas.store.event_numbers import StoredEventNumbers
from atlas.store.sessions import Message, add_message, create_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_machine_broker import FakeMachineBroker
from tests.waits import HANG_GUARD

pytestmark = pytest.mark.anyio
URL = "https://example.com/done"


def _still() -> datetime:
    return datetime.fromtimestamp(1000, UTC)


# A pass on a clock that doesn't move, whose budget is never spent: every owed Stop due goes.
PASS = Budget(_still)


def _stopped_tasks(database: sqlite3.Connection, count: int) -> None:
    create_session(database, "stops", source="chat", model="gpt-6-luna", now=1.0)
    for number in range(count):
        message_id = add_message(database, "stops", Message("user", f"Task {number}"), now=1.0)
        task = tasks.begin(
            database,
            session_id="stops",
            message_id=message_id,
            instruction=f"Task {number}",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=1.0,
        )
        tasks.stop(database, task.id, now=2.0)


def _owed(database: sqlite3.Connection) -> int:
    return database.execute("SELECT COUNT(*) FROM task_revocations").fetchone()[0]


async def test_owed_stops_wait_for_a_wake_then_all_go_out_in_one_pass() -> None:
    database = db.connect()
    _stopped_tasks(database, 5)
    asleep = True
    stops: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        if asleep:
            raise httpx.ConnectTimeout("a stopped machine never answers", request=request)
        if request.url.path == "/tasks/stop":
            stops.append(request.url.path)
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"url": URL, "title": "Done", "snapshot": "Complete"})

    knocks = 0

    def counted(request: httpx.Request) -> httpx.Response:
        nonlocal knocks
        knocks += 1
        return respond(request)

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(counted),
        waker=FakeMachineBroker(),
    )
    try:
        # Asleep far longer than five tries' worth of waits: waiting for a wake is not a try.
        for now in range(100, 1000, 60):
            await retry_revocations(database, computer, now=now, budget=PASS)
        assert knocks == 1
        assert _owed(database) == 5

        asleep = False
        await computer.click(21, Asker("stops", "chat"))
        await retry_revocations(database, computer, now=1000, budget=PASS)
        assert stops == ["/tasks/stop"] * 5
        assert _owed(database) == 0
    finally:
        await computer.aclose()
        database.close()


async def test_without_a_broker_owed_stops_keep_being_tried() -> None:
    database = db.connect()
    _stopped_tasks(database, 1)
    knocks = 0

    def unreachable(request: httpx.Request) -> httpx.Response:
        nonlocal knocks
        knocks += 1
        raise httpx.ConnectError("nothing listening", request=request)

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(unreachable)
    )
    try:
        for now in range(100, 1000, 60):
            await retry_revocations(database, computer, now=now, budget=PASS)
        assert knocks == 15
        assert _owed(database) == 1
    finally:
        await computer.aclose()
        database.close()


def _chats_with_tasks(database: sqlite3.Connection, count: int) -> list[str]:
    chats = [f"chat-{number}" for number in range(count)]
    for chat in chats:
        create_session(database, chat, source="chat", model="gpt-6-luna", now=1.0)
        message_id = add_message(database, chat, Message("user", "Research Dana"), now=1.0)
        tasks.begin(
            database,
            session_id=chat,
            message_id=message_id,
            instruction="Research Dana",
            trigger="chat",
            toolset="chat",
            owner="test",
            now=1.0,
        )
    return chats


def _queued_cleanups(database: sqlite3.Connection) -> list[tuple[int, float]]:
    return database.execute("SELECT attempts,retry_at FROM task_cleanup").fetchall()


@pytest.fixture
async def engine() -> AsyncIterator[tuple[sqlite3.Connection, Agent, LiveSessions, Using]]:
    database = db.connect()
    agent = Agent(database, None, language_model=config.language_model(), profile="dana")
    using = Using(database, Providers(), lambda: datetime.fromtimestamp(100, UTC))
    try:
        yield database, agent, LiveSessions(numbers=StoredEventNumbers(database)), using
    finally:
        await agent.aclose()
        database.close()


async def test_deleting_chats_while_the_machine_sleeps_knocks_once_then_all_go_on_a_wake(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database, agent, sessions, using = engine
    chats = _chats_with_tasks(database, 4)
    asleep = True
    deletes: list[str] = []
    knocks = 0

    def respond(request: httpx.Request) -> httpx.Response:
        nonlocal knocks
        knocks += 1
        if asleep:
            raise httpx.ConnectTimeout("a stopped machine never answers", request=request)
        if request.url.path == "/tasks/delete":
            deletes.append(request.url.path)
            return httpx.Response(200, json={})
        return httpx.Response(200, json={"url": URL, "title": "Done", "snapshot": "Complete"})

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=FakeMachineBroker(),
    )
    try:
        for chat in chats:
            await forget_session(database, agent, sessions, computer, chat, 100, using=using)
        for now in range(110, 1000, 60):
            await retry_cleanup(database, computer, now)
        assert knocks == 1
        assert _queued_cleanups(database) == [(0, 0.0)] * 4
        assert database.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 0

        asleep = False
        await computer.click(21, Asker("chat-0", "chat"))
        await retry_cleanup(database, computer, 1000)
        assert deletes == ["/tasks/delete"] * 4
        assert _queued_cleanups(database) == []
    finally:
        await computer.aclose()


async def test_without_a_broker_deletes_keep_being_tried(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database, agent, sessions, using = engine
    chats = _chats_with_tasks(database, 2)
    knocks = 0

    def unreachable(request: httpx.Request) -> httpx.Response:
        nonlocal knocks
        knocks += 1
        raise httpx.ConnectError("nothing listening", request=request)

    computer = CloudComputer(
        "http://cloud.test", "test-key", transport=httpx.MockTransport(unreachable)
    )
    try:
        for chat in chats:
            await forget_session(database, agent, sessions, computer, chat, 100, using=using)
        assert knocks == 2
        await retry_cleanup(database, computer, 1000)
        assert knocks == 4
        assert [attempts for attempts, _ in _queued_cleanups(database)] == [2, 2]
    finally:
        await computer.aclose()


class _Machine:
    """A cloud computer the broker wakes, which never answers while `asleep`; with
    `wakes_while_connecting`, a step's wake reaches ready before the next knock fails."""

    def __init__(self) -> None:
        self.asleep = True
        self.wakes_while_connecting = False
        self.knocks = 0
        self.deletes = 0
        self.broker = FakeMachineBroker()
        self.computer = CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(self.respond),
            waker=self.broker,
            wait=_no_wait,
        )

    async def respond(self, request: httpx.Request) -> httpx.Response:
        self.knocks += 1
        if self.wakes_while_connecting:
            self.wakes_while_connecting = False
            await self.computer.wake_recovery.awake(None)
        if self.asleep:
            raise httpx.ConnectTimeout("a stopped machine never answers", request=request)
        if request.url.path == "/tasks/delete":
            self.deletes += 1
        return httpx.Response(200, json={})


async def _no_wait(seconds: float) -> None:
    pass


async def _held_cleanup(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using], machine: _Machine
) -> None:
    database, agent, sessions, using = engine
    (chat,) = _chats_with_tasks(database, 1)
    await forget_session(database, agent, sessions, machine.computer, chat, 100, using=using)
    await retry_cleanup(database, machine.computer, 110)
    assert (machine.knocks, _queued_cleanups(database)) == (1, [(0, 0.0)]), "the cleanup is held"


async def test_an_early_wake_that_reaches_ready_lets_held_cleanups_go(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    machine = _Machine()
    ready = asyncio.Event()

    def listen(session: str, update: ComputerUpdate) -> None:
        if update.state == "ready":
            ready.set()

    machine.computer.listen(listen)
    try:
        await _held_cleanup(engine, machine)
        machine.asleep = False
        machine.broker.answers(Waking("starting"))
        await machine.computer.wake_recovery.present("typing", session_id="chat")
        await asyncio.wait_for(ready.wait(), HANG_GUARD)
        await retry_cleanup(engine[0], machine.computer, 120)
        assert machine.deletes == 1
        assert _queued_cleanups(engine[0]) == []
    finally:
        await machine.computer.aclose()


async def test_the_broker_saying_ready_itself_lets_held_cleanups_go(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    machine = _Machine()
    ready = asyncio.Event()

    def heard(update: ComputerUpdate) -> None:
        if update.state == "ready":
            ready.set()

    following = asyncio.create_task(machine.computer.wake_recovery.follow(heard))
    try:
        await _held_cleanup(engine, machine)
        machine.asleep = False
        machine.broker.decides(Waking("ready"))
        await asyncio.wait_for(ready.wait(), HANG_GUARD)
        await retry_cleanup(engine[0], machine.computer, 120)
        assert machine.deletes == 1
        assert _queued_cleanups(engine[0]) == []
    finally:
        following.cancel()
        await asyncio.gather(following, return_exceptions=True)
        await machine.computer.aclose()


async def test_a_wake_while_a_cleanup_fails_to_connect_leaves_nothing_held(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database, agent, sessions, using = engine
    (chat,) = _chats_with_tasks(database, 1)
    machine = _Machine()
    machine.wakes_while_connecting = True
    try:
        await forget_session(database, agent, sessions, machine.computer, chat, 100, using=using)
        machine.asleep = False
        await retry_cleanup(database, machine.computer, 110)
        assert machine.deletes == 1
        assert _queued_cleanups(database) == []
    finally:
        await machine.computer.aclose()


async def test_a_cleanup_that_finds_the_machine_asleep_holds_owed_stops(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database = engine[0]
    _stopped_tasks(database, 2)
    machine = _Machine()
    try:
        await _held_cleanup(engine, machine)
        owed = _owed(database)
        await retry_revocations(database, machine.computer, now=120, budget=PASS)
        assert machine.knocks == 1
        assert _owed(database) == owed
        tries = database.execute("SELECT COUNT(*) FROM task_revocation_tries").fetchone()[0]
        assert tries == 0
    finally:
        await machine.computer.aclose()


async def test_a_stop_that_finds_the_machine_asleep_holds_cleanups(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database, agent, sessions, using = engine
    _stopped_tasks(database, 1)
    (chat,) = _chats_with_tasks(database, 1)
    machine = _Machine()
    try:
        await retry_revocations(database, machine.computer, now=90, budget=PASS)
        assert machine.knocks == 1
        await forget_session(database, agent, sessions, machine.computer, chat, 100, using=using)
        await retry_cleanup(database, machine.computer, 110)
        assert machine.knocks == 1
        assert _queued_cleanups(database) == [(0, 0.0)]
    finally:
        await machine.computer.aclose()


def _answering(
    answer: Callable[[httpx.Request], httpx.Response],
) -> tuple[CloudComputer, list[str]]:
    stops: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        stops.append(request.url.path)
        return answer(request)

    computer = CloudComputer(
        "http://cloud.test",
        "test-key",
        transport=httpx.MockTransport(respond),
        waker=FakeMachineBroker(),
    )
    return computer, stops


@pytest.mark.parametrize("status", [400, 401, 403, 404, 409, 422])
async def test_a_stop_the_cloud_computer_refuses_is_given_up_after_one_try(
    status: int, caplog: pytest.LogCaptureFixture
) -> None:
    database = db.connect()
    _stopped_tasks(database, 1)
    computer, stops = _answering(lambda _: httpx.Response(status, json={"error": "Invalid."}))
    try:
        await retry_revocations(database, computer, now=100, budget=PASS)
        await retry_revocations(database, computer, now=200, budget=PASS)
        assert stops == ["/tasks/stop"]
        assert _owed(database) == 0
        assert f"refused it (HTTP {status})" in caplog.text
    finally:
        await computer.aclose()
        database.close()


def _timed_out(request: httpx.Request) -> httpx.Response:
    raise httpx.ReadTimeout("no answer in time", request=request)


def _failing(status: int) -> Callable[[httpx.Request], httpx.Response]:
    def answer(_: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": "Not now."})

    return answer


@pytest.mark.parametrize(
    "answer",
    [_failing(500), _failing(503), _failing(408), _failing(429), _timed_out],
    ids=["500", "503", "408", "429", "timeout"],
)
async def test_a_stop_that_keeps_failing_waits_longer_each_time_then_is_given_up(
    answer: Callable[[httpx.Request], httpx.Response], caplog: pytest.LogCaptureFixture
) -> None:
    database = db.connect()
    _stopped_tasks(database, 1)
    computer, stops = _answering(answer)
    tried_at: list[float] = []
    try:
        # A pass every second for five minutes: tries come 5, 10, 20 and 40 s apart.
        for now in range(100, 400):
            before = len(stops)
            await retry_revocations(database, computer, now=now, budget=PASS)
            if len(stops) > before:
                tried_at.append(now)
        assert tried_at == [100, 105, 115, 135, 175]
        assert _owed(database) == 0
        assert "after 5 tries" in caplog.text
    finally:
        await computer.aclose()
        database.close()


async def test_a_stop_that_gets_through_after_failing_leaves_nothing_owed() -> None:
    database = db.connect()
    _stopped_tasks(database, 1)
    answers = iter([503, 503, 200])
    computer, stops = _answering(lambda _: httpx.Response(next(answers), json={}))
    try:
        for now in range(100, 200):
            await retry_revocations(database, computer, now=now, budget=PASS)
        assert stops == ["/tasks/stop"] * 3
        assert _owed(database) == 0
        assert database.execute("SELECT COUNT(*) FROM task_revocation_tries").fetchone()[0] == 0
    finally:
        await computer.aclose()
        database.close()


def _owe_cleanups(database: sqlite3.Connection, count: int) -> None:
    """`count` cleanups owed for tasks deleted while the machine slept, as a reset leaves them."""
    with db.transaction(database):
        database.executemany(
            "INSERT INTO task_cleanup(task_id,session_id,trigger,epoch) VALUES(?,?,?,?)",
            [(f"gone-{number}", f"chat-gone-{number}", "chat", 1) for number in range(count)],
        )


class _Awake:
    """A woken cloud computer counting the cleanups and Stops it answered and how many were in
    flight at once. Each answer moves the engine's `clock` on by `each`, as answering takes."""

    def __init__(self, clock: MovableClock, each: timedelta) -> None:
        self.clock, self.each = clock, each
        self.deletes = 0
        self.stops = 0
        self.in_flight = 0
        self.most_at_once = 0
        self.computer = CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(self.respond),
            waker=FakeMachineBroker(),
        )

    async def respond(self, request: httpx.Request) -> httpx.Response:
        if request.url.path not in ("/tasks/delete", "/tasks/stop"):
            return httpx.Response(200, json={})
        self.in_flight += 1
        self.most_at_once = max(self.most_at_once, self.in_flight)
        try:
            # A moment on the event loop, so the sends in flight overlap as on the network.
            await asyncio.sleep(0.001)
        finally:
            self.in_flight -= 1
        self.clock.now += self.each
        if request.url.path == "/tasks/delete":
            self.deletes += 1
        else:
            self.stops += 1
        return httpx.Response(200, json={})


def _at_1000() -> MovableClock:
    return MovableClock(datetime.fromtimestamp(1000, UTC))


async def _upkeep(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using], machine: _Awake
) -> None:
    database, agent, sessions, _ = engine
    recovery = TaskRecovery(
        agent, sessions, database, machine.clock, machine.computer, None, None, None
    )
    await recovery.cloud_upkeep()


async def test_one_upkeep_pass_after_a_wake_sends_a_reset_worth_of_cleanups_eight_at_a_time(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    _owe_cleanups(engine[0], 200)
    machine = _Awake(_at_1000(), timedelta(milliseconds=1))
    try:
        await _upkeep(engine, machine)
        assert machine.deletes == 200
        assert machine.most_at_once == 8
        assert _queued_cleanups(engine[0]) == []
    finally:
        await machine.computer.aclose()


async def test_an_upkeep_pass_stops_sending_cleanups_once_its_budget_is_spent_on_its_clock(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    _owe_cleanups(engine[0], 1000)
    # Each answer half a second on the upkeep's clock: ten answers spend the pass's five seconds.
    machine = _Awake(_at_1000(), timedelta(seconds=0.5))
    try:
        await _upkeep(engine, machine)
        assert machine.most_at_once == 8
        # The answers that spend it, and at most the seven still in flight then, past it.
        assert 8 < machine.deletes <= 10 + 7
        assert len(_queued_cleanups(engine[0])) == 1000 - machine.deletes
    finally:
        await machine.computer.aclose()


async def test_deleting_a_chat_sends_only_eight_cleanups_however_many_are_owed(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database, agent, sessions, using = engine
    _owe_cleanups(database, 200)
    (chat,) = _chats_with_tasks(database, 1)
    machine = _Awake(_at_1000(), timedelta(milliseconds=1))
    try:
        await forget_session(database, agent, sessions, machine.computer, chat, 1000, using=using)
        assert machine.deletes == 8
        assert len(_queued_cleanups(database)) == 201 - 8
    finally:
        await machine.computer.aclose()


async def test_an_upkeep_pass_sends_a_resets_owed_stops_eight_at_a_time_within_its_budget(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    database = engine[0]
    with db.transaction(database):
        database.executemany(
            "INSERT INTO task_revocations(task_id,epoch,session_id,trigger) VALUES(?,?,?,?)",
            [(f"gone-{number}", 1, f"chat-gone-{number}", "chat") for number in range(1000)],
        )
    # One at a time, a thousand Stops answering in half a second each would hold the pass 500 s.
    machine = _Awake(_at_1000(), timedelta(seconds=0.5))
    try:
        await _upkeep(engine, machine)
        assert machine.most_at_once == 8
        assert 8 < machine.stops <= 10 + 7
        assert _owed(database) == 1000 - machine.stops
    finally:
        await machine.computer.aclose()


class _Locked(_Awake):
    """A woken cloud computer whose answer to one cleanup comes as the engine's database is held
    by another writer, so recording it fails."""

    async def respond(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tasks/delete" and b'"gone-3"' in request.content:
            raise sqlite3.OperationalError("database is locked")
        return await super().respond(request)


async def test_an_unexpected_error_stops_every_cleanup_still_sending_with_it(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions, Using],
) -> None:
    _owe_cleanups(engine[0], 200)
    machine = _Locked(_at_1000(), timedelta(milliseconds=1))
    try:
        with pytest.raises(sqlite3.OperationalError, match="database is locked"):
            await _upkeep(engine, machine)
        assert machine.in_flight == 0, "no cleanup goes on sending outside the upkeep pass"
        assert len(_queued_cleanups(engine[0])) == 200 - machine.deletes
    finally:
        await machine.computer.aclose()
