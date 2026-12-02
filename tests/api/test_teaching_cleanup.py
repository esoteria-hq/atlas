"""A demonstration's recording on a sleeping cloud computer waits for it to wake, as owed Stops and
deleted tasks' cleanups do: once a call that never wakes the machine can't connect, following,
publishing and deleting recordings touch no network until the machine is reported ready, then go
through. Publishing and deleting keep the long wait the encoder needs."""

import json
import sqlite3
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import pytest

from atlas import config
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.background_loops import BackgroundLoops
from atlas.api.card_publications import CardPublications
from atlas.api.live_sessions import LiveSessions
from atlas.api.task_cleanup import forget_session, retry_cleanup
from atlas.api.teaching_processor import TeachingProcessor
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.harness.agent import Agent
from atlas.integrations.cloud_computer import CloudComputer
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.machine_broker import Waking
from atlas.integrations.providers import Providers
from atlas.store import db, demonstrations, tasks
from atlas.store.event_numbers import StoredEventNumbers
from atlas.store.sessions import Message, add_message, create_session
from tests.fakes.clock import MovableClock
from tests.fakes.fake_machine_broker import FakeMachineBroker

pytestmark = pytest.mark.anyio
SESSION = "~/teach-sessions/teach-20261119T120000Z-demo"


class _Broker(FakeMachineBroker):
    """The machine broker, whose wake brings `machine` up."""

    def __init__(self, machine: "_Machine") -> None:
        super().__init__()
        self.machine = machine

    async def wake(self, reason: str = "") -> Waking:
        self.machine.asleep = False
        return await super().wake(reason)


class _Machine:
    """A cloud computer the broker wakes, which never answers while `asleep`, nor the next
    `blips` requests while awake; it counts every contact, the paths it answered and each
    recording it deleted, and answers a publish after `publishing` seconds and a delete after
    `deleting`: a request that waits less gives up first, as its client would."""

    def __init__(self) -> None:
        self.asleep = True
        self.blips = 0
        self.publishing = 0.0
        self.deleting = 0.0
        self.knocks = 0
        self.answered: list[str] = []
        self.deleted: list[str] = []
        self.broker = _Broker(self)
        self.computer = CloudComputer(
            "http://cloud.test",
            "test-key",
            transport=httpx.MockTransport(self.respond),
            waker=self.broker,
            wait=_no_wait,
        )

    async def respond(self, request: httpx.Request) -> httpx.Response:
        self.knocks += 1
        if self.asleep:
            raise httpx.ConnectTimeout("a stopped machine never answers", request=request)
        if self.blips:
            self.blips -= 1
            raise httpx.ConnectTimeout("a blip on the network", request=request)
        path = request.url.path
        self.answered.append(path)
        if path == "/screen/teaching/delete":
            _answers_after(request, self.deleting)
            self.deleted.append(_identity(request))
            return httpx.Response(200, json={})
        if path == "/screen/teaching/finish":
            _answers_after(request, self.publishing)
            return httpx.Response(200, json={"status": "captured", "session": SESSION})
        if path == "/screen/teaching/status":
            return httpx.Response(200, json={"status": "recording"})
        return httpx.Response(200, json={})

    async def wakes(self) -> None:
        """The machine comes up and a step's wake hears the broker say it is ready."""
        self.asleep = False
        await self.computer.wake_recovery.awake(None)


def _answers_after(request: httpx.Request, seconds: float) -> None:
    """The machine answers `request` `seconds` after it came: one that waits less for its answer
    times out first."""
    timeout = request.extensions["timeout"]
    if seconds > timeout["read"]:
        raise httpx.ReadTimeout("the machine answered too late", request=request)


def _identity(request: httpx.Request) -> str:
    return str(json.loads(request.content)["id"])


async def _no_wait(seconds: float) -> None:
    pass


@dataclass
class _Engine:
    database: sqlite3.Connection
    agent: Agent
    sessions: LiveSessions
    using: Using
    machine: _Machine
    teaching: TeachingProcessor


@pytest.fixture
async def engine() -> AsyncIterator[_Engine]:
    database = db.connect()
    clock = MovableClock(datetime(2026, 11, 19, 12, 0, tzinfo=UTC))
    agent = Agent(database, None, language_model=config.language_model(), profile="dana")
    using = Using(database, Providers(), clock)
    sessions = LiveSessions(numbers=StoredEventNumbers(database))
    sessions.approvals = CardPublications(database, sessions, clock)
    desk = ApprovalDesk(
        using,
        sessions.approvals,
        Devices(database, clock),
        rolodex_written=lambda: None,
        one_offs=BackgroundLoops().one_offs,
    )
    machine = _Machine()
    teaching = TeachingProcessor(
        database, computer=machine.computer, clock=clock, agent=agent, sessions=sessions, desk=desk
    )
    try:
        yield _Engine(database, agent, sessions, using, machine, teaching)
    finally:
        await machine.computer.aclose()
        await agent.aclose()
        database.close()


def _chat_task(database: sqlite3.Connection, chat: str) -> tasks.Task:
    create_session(database, chat, source="chat", model="gpt-6-luna", now=1.0)
    message_id = add_message(database, chat, Message("user", "Prepare the computer"), now=1.0)
    task = tasks.begin(
        database,
        session_id=chat,
        message_id=message_id,
        instruction="Prepare the computer",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=1.0,
    )
    return task


def _demonstration(database: sqlite3.Connection, identity: str, state: str) -> None:
    """A demonstration of `identity` in its own chat's task, in `state`; a discarded one is still
    owed its recording's delete."""
    task = _chat_task(database, f"chat-{identity}")
    demonstrations.create(
        database,
        id=identity,
        session_id=task.session_id,
        task_id=task.id,
        epoch=task.epoch,
        goal="",
        state=state,
        started_at=1.0,
        deadline=601.0,
        cleanup_pending=1 if state == "cancelled" else 0,
    )


def _owed_deletes(database: sqlite3.Connection) -> list[str]:
    return [
        row["id"]
        for row in demonstrations.pending(database)
        if row["state"] == "cancelled" and row["cleanup_pending"]
    ]


async def _passes(teaching: TeachingProcessor, count: int) -> None:
    """`count` of the watch loop's passes over pending demonstrations."""
    for _ in range(count):
        for row in demonstrations.pending(teaching.database):
            await teaching.refresh(row["id"])


async def test_recordings_owed_a_delete_knock_once_on_a_sleeping_machine_then_go_on_its_wake(
    engine: _Engine,
) -> None:
    _demonstration(engine.database, "first", "cancelled")
    _demonstration(engine.database, "second", "cancelled")

    await _passes(engine.teaching, 30)
    assert engine.machine.knocks == 1, "one knock finds the machine asleep; the rest wait for it"
    assert _owed_deletes(engine.database) == ["first", "second"]

    await engine.machine.wakes()
    await _passes(engine.teaching, 1)
    assert sorted(engine.machine.deleted) == ["first", "second"]
    assert _owed_deletes(engine.database) == []


async def test_a_deleted_tasks_cleanup_that_found_the_machine_asleep_holds_recordings_too(
    engine: _Engine,
) -> None:
    _demonstration(engine.database, "demo", "cancelled")
    _chat_task(engine.database, "deleted")
    await forget_session(
        engine.database,
        engine.agent,
        engine.sessions,
        engine.machine.computer,
        "deleted",
        100,
        using=engine.using,
    )
    await retry_cleanup(engine.database, engine.machine.computer, 110)
    knocked = engine.machine.knocks

    await _passes(engine.teaching, 5)
    assert engine.machine.knocks == knocked
    assert _owed_deletes(engine.database) == ["demo"]


async def test_following_a_recording_on_a_sleeping_machine_knocks_once_until_it_wakes(
    engine: _Engine,
) -> None:
    _demonstration(engine.database, "demo", "recording")

    await _passes(engine.teaching, 30)
    assert engine.machine.knocks == 1
    row = demonstrations.find(engine.database, "demo")
    assert row is not None and row["state"] == "recording"

    await engine.machine.wakes()
    await _passes(engine.teaching, 1)
    assert engine.machine.knocks == 2
    row = demonstrations.find(engine.database, "demo")
    assert row is not None and row["state"] == "recording"


async def test_publishing_a_finished_recording_on_a_sleeping_machine_waits_for_its_wake(
    engine: _Engine,
) -> None:
    _demonstration(engine.database, "demo", "captured")

    await _passes(engine.teaching, 30)
    assert engine.machine.knocks == 1
    row = demonstrations.find(engine.database, "demo")
    assert row is not None and row["state"] == "captured" and row["evidence"] == "{}"


async def test_a_publish_that_takes_longer_than_a_stop_still_lands(engine: _Engine) -> None:
    _demonstration(engine.database, "demo", "captured")
    engine.machine.asleep = False
    engine.machine.publishing = 5.5

    await _passes(engine.teaching, 1)

    published = demonstrations.find(engine.database, "demo")
    assert published is not None and SESSION in published["evidence"]


def _recording(database: sqlite3.Connection) -> Asker:
    """A demonstration recording in its chat's task, and that task as it asks the machine."""
    _demonstration(database, "demo", "recording")
    row = demonstrations.find(database, "demo")
    assert row is not None
    return Asker(row["session_id"], "chat", row["task_id"], row["epoch"])


async def test_a_blip_on_an_awake_machine_holds_a_recording_only_until_the_machine_answers(
    engine: _Engine,
) -> None:
    task = _recording(engine.database)
    engine.machine.asleep = False
    await engine.machine.computer.claim_task(task)
    engine.machine.blips = 1
    await _passes(engine.teaching, 1)
    knocked = engine.machine.knocks
    await _passes(engine.teaching, 3)
    assert engine.machine.knocks == knocked, "the blip holds the recording, untried"

    # The upkeep's heartbeat answered: the machine is awake, so the recording is followed again
    # without waiting for a wake.
    await engine.machine.computer.renew_tasks(frozenset({task.task_id or ""}))
    await _passes(engine.teaching, 1)
    assert engine.machine.answered.count("/screen/teaching/status") == 1
    row = demonstrations.find(engine.database, "demo")
    assert row is not None and row["state"] == "recording"


async def test_starting_a_demonstration_wakes_a_machine_found_asleep(engine: _Engine) -> None:
    task = _recording(engine.database)
    await _passes(engine.teaching, 1)
    assert engine.machine.knocks == 1, "following the recording found the machine asleep"

    await engine.machine.computer.recordings.teaching(
        "start", task.task_id or "", task.epoch or 0, {"id": "next"}, session_id=task.session_id
    )
    assert engine.machine.broker.wakes == 1
    assert "/screen/teaching/start" in engine.machine.answered


async def test_a_delete_of_a_recording_still_recording_lands_while_its_encoder_closes(
    engine: _Engine,
) -> None:
    _demonstration(engine.database, "demo", "cancelled")
    engine.machine.asleep = False
    # The machine waits up to 10 s for the encoder to close the file, then kills it.
    engine.machine.deleting = 10.5

    await _passes(engine.teaching, 1)

    assert engine.machine.deleted == ["demo"]
    assert _owed_deletes(engine.database) == []
