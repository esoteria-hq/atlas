"""The fresh-read policy, once for every source: what the work does after a read, whatever the read
gave and whatever changed while it was in flight, with stub adapters and no engine
(.scratch/fresh-reads/issues/03)."""

import asyncio
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest

from atlas import paths
from atlas.api import fresh_reads
from atlas.api.fresh_reads import Fresh, Gone, Reader, Settled, Transient, Unreadable
from atlas.authority import AuthorityChanged
from atlas.config import Efforts, LanguageModelConfig
from atlas.connections.reach import Using
from atlas.devices.devices import NotAnswered, Refused
from atlas.harness.agent import Agent
from atlas.integrations.errors import ProviderError
from atlas.integrations.providers import Providers
from atlas.proactive import events
from atlas.store import observations, routine_recovery, sessions, source_positions, tasks
from atlas.store.connections import save_connection
from atlas.store.db import connect
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

NOW = 1791532800.0
CHANGED = "the source's binding changed"
UNREADABLE = "Restore the source to continue: "
SILENT = "The source did not answer in time."


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


@pytest.fixture
def agent(database: sqlite3.Connection, fake_openai: FakeOpenAI) -> Agent:
    return Agent(
        database,
        fake_openai.client(),
        language_model=LanguageModelConfig(
            model="gpt-6-luna",
            effort=Efforts(
                run="high",
                compression_summary="high",
                memory_upkeep="high",
                title="none",
                rolodex="low",
                vision="medium",
            ),
            compress_at_tokens=250_000,
        ),
        profile="dana",
        clock=lambda: datetime.fromtimestamp(NOW, UTC),
    )


class World:
    """What the policy reads around the read: whether what admitted the work still holds."""

    def __init__(self, connection_id: str) -> None:
        self.connection_id = connection_id
        self.admitted = True
        self.bound = True


@pytest.fixture
def world(database: sqlite3.Connection) -> World:
    account = save_connection(
        database, provider="slack", address="dana@acme.com", name="Dana", scopes=(), now=NOW
    )
    return World(account.id)


def _work(
    agent: Agent, database: sqlite3.Connection, world: World, *, toolset: str = ""
) -> tasks.Task:
    """Event work admitted and claimed by this run, as the recovery loop hands it to the read."""
    task_id = events.enqueue(agent, database, _observation(world), NOW)
    assert task_id is not None
    if toolset:
        database.execute("UPDATE tasks SET toolset=? WHERE id=?", (toolset, task_id))
    claimed = tasks.claim(database, task_id, "engine", now=NOW)
    assert claimed is not None
    return claimed


def _observation(world: World) -> observations.Observation:
    return observations.Observation(
        "linear.issue", world.connection_id, "ISSUE-1", "v1", NOW, {"route": "route-1"}
    )


def _switch_off_proactivity(
    _task: tasks.Task, _world: World, _database: sqlite3.Connection
) -> None:
    paths.config_file().write_text("proactivity:\n  enabled: false\n")


def _stop(task: tasks.Task, _world: World, database: sqlite3.Connection) -> None:
    tasks.stop(database, task.id, now=NOW)


def _lose_admission(_task: tasks.Task, world: World, _database: sqlite3.Connection) -> None:
    world.admitted = False


def _lose_binding(_task: tasks.Task, world: World, _database: sqlite3.Connection) -> None:
    world.bound = False


type Meanwhile = Callable[[tasks.Task, World, sqlite3.Connection], None]


async def _prepare(
    agent: Agent,
    database: sqlite3.Connection,
    world: World,
    task: tasks.Task,
    answer: Any,
    *,
    meanwhile: Meanwhile | None = None,
    **reader: Any,
) -> bool:
    """The policy over a stub adapter that, while it reads, lets `meanwhile` happen, then gives
    `answer` (a `Fresh`) or raises it."""

    async def read(*_args: object) -> Fresh:
        if meanwhile is not None:
            meanwhile(task, world, database)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    return await fresh_reads.prepare(
        agent,
        Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC)),
        task,
        _observation(world),
        Reader(
            read=read,
            changed=CHANGED,
            unreadable=UNREADABLE,
            silent=SILENT,
            bound=lambda _database, _observation: world.bound,
            **reader,
        ),
        current=lambda _database, _observation: world.admitted,
    )


def _state(database: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    """What the user and Admins can see of the work after the read."""
    found = tasks.find(database, task_id)
    assert found is not None
    stuck = database.execute(
        "SELECT reason FROM stuck_cards WHERE task_id=? OR stuck_task_id=?", (task_id, task_id)
    ).fetchone()
    return {
        "status": found.status,
        "wait": found.wait_reason,
        "stuck": stuck[0] if stuck else None,
        "fenced": tasks.fenced_because(database, task_id),
    }


# Every outcome a read may end in, as the adapter answers it.
_OUTCOMES: dict[str, Any] = {
    "fresh": Fresh({"current_issue": {"id": "ISSUE-1"}}),
    "settled": Settled(),
    "gone": Gone("the item left what the binding watches"),
    "unreadable": Unreadable("The token was revoked."),
    "transient": Transient("The provider is busy."),
    "authority changed": AuthorityChanged("The binding changed."),
    "provider failed": ProviderError("failed", "The provider failed."),
    "provider rate limited": ProviderError("rate_limited", "The provider is busy."),
    "provider refused": ProviderError("not_allowed", "The provider refused."),
    "timeout": TimeoutError(),
    "network error": httpx.ConnectError("connection refused"),
    "device not answering": NotAnswered("The Mac did not answer.", asked=True),
    "device refusing": Refused("switched_off", "Notes is switched off on the Mac."),
}


@pytest.mark.parametrize("outcome", list(_OUTCOMES))
async def test_with_proactivity_switched_off_mid_read_the_work_is_ready_for_later(
    agent: Agent, database: sqlite3.Connection, world: World, outcome: str
) -> None:
    task = _work(agent, database, world)

    started = await _prepare(
        agent, database, world, task, _OUTCOMES[outcome], meanwhile=_switch_off_proactivity
    )

    assert started is False
    assert _state(database, task.id) == {
        "status": "ready",
        "wait": None,
        "stuck": None,
        "fenced": None,
    }


@pytest.mark.parametrize("outcome", list(_OUTCOMES))
async def test_work_the_user_stopped_mid_read_is_left_as_it_is(
    agent: Agent, database: sqlite3.Connection, world: World, outcome: str
) -> None:
    task = _work(agent, database, world)

    started = await _prepare(agent, database, world, task, _OUTCOMES[outcome], meanwhile=_stop)

    assert started is False
    assert _state(database, task.id) == {
        "status": "stopped",
        "wait": None,
        "stuck": None,
        "fenced": None,
    }


@pytest.mark.parametrize("meanwhile", [_lose_admission, _lose_binding])
@pytest.mark.parametrize("outcome", [o for o in _OUTCOMES if o != "gone"])
async def test_once_what_admitted_the_work_changes_mid_read_it_is_fenced(
    agent: Agent, database: sqlite3.Connection, world: World, outcome: str, meanwhile: Meanwhile
) -> None:
    task = _work(agent, database, world)

    started = await _prepare(agent, database, world, task, _OUTCOMES[outcome], meanwhile=meanwhile)

    assert started is False
    assert _state(database, task.id)["fenced"] == CHANGED
    assert _state(database, task.id)["stuck"] is None


async def test_a_fresh_read_is_added_as_atlass_own_message_and_the_work_starts(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)
    before = len(sessions.active_messages(database, task.session_id))

    started = await _prepare(
        agent,
        database,
        world,
        task,
        Fresh({"current_issue": {"id": "ISSUE-1", "title": "Pilot pricing"}}, ["comments"]),
    )

    assert started is True
    added = sessions.active_messages(database, task.session_id)[before:]
    assert len(added) == 1
    assert "Pilot pricing" in str(added[0].content) and "comments" in str(added[0].content)
    assert _state(database, task.id) == {
        "status": "running",
        "wait": None,
        "stuck": None,
        "fenced": None,
    }


async def test_a_source_gone_from_what_admitted_the_work_fences_it_with_its_own_words(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, Gone("the user left the conversation"))

    assert _state(database, task.id)["fenced"] == "the user left the conversation"


async def test_an_authority_change_during_the_read_fences_with_the_familys_words(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, AuthorityChanged("Task ownership changed."))

    assert _state(database, task.id)["fenced"] == CHANGED


async def test_settled_work_completes_without_starting(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    started = await _prepare(agent, database, world, task, Settled())

    assert started is False
    assert _state(database, task.id)["status"] == "completed"


@pytest.mark.parametrize(
    "outcome",
    [
        "transient",
        "provider failed",
        "provider rate limited",
        "timeout",
        "network error",
        "device not answering",
    ],
)
async def test_a_source_that_may_answer_again_is_retried_quietly(
    agent: Agent, database: sqlite3.Connection, world: World, outcome: str
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, _OUTCOMES[outcome])

    assert _state(database, task.id) == {
        "status": "waiting",
        "wait": "routine-retry",
        "stuck": None,
        "fenced": None,
    }
    assert routine_recovery.retries_used(database, task.id) == 1


async def test_once_retrying_cannot_help_the_card_is_stuck_with_the_familys_sentence(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)
    for _ in range(routine_recovery.MOST_RETRIES):
        await _prepare(agent, database, world, task, Transient("The provider is busy."))
        routine_recovery.wake(database, NOW + 3600)
        claimed = tasks.claim(database, task.id, "engine", now=NOW)
        assert claimed is not None
        task = claimed

    await _prepare(agent, database, world, task, Transient("The provider is busy."))

    assert _state(database, task.id)["stuck"] == UNREADABLE + "The provider is busy."


@pytest.mark.parametrize(
    ("outcome", "reason"),
    [
        ("unreadable", "The token was revoked."),
        ("provider refused", "The provider refused."),
        ("device refusing", "Notes is switched off on the Mac."),
    ],
)
async def test_a_source_only_the_user_can_restore_makes_the_card_stuck_at_once(
    agent: Agent, database: sqlite3.Connection, world: World, outcome: str, reason: str
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, _OUTCOMES[outcome])

    state = _state(database, task.id)
    assert state["stuck"] == UNREADABLE + reason
    assert routine_recovery.retries_used(database, task.id) == 0


async def test_an_unreadable_source_with_its_own_sentence_says_that_sentence(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)
    sentence = "Mail access changed. Reconnect the required account to continue this work."

    await _prepare(
        agent, database, world, task, Unreadable("Mail access changed.", sentence=sentence)
    )

    assert _state(database, task.id)["stuck"] == sentence


async def test_a_read_that_outlasts_its_time_limit_is_retried_with_the_familys_silent_words(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    async def slow(*_args: object) -> Fresh:
        await asyncio.sleep(5)
        return Fresh({})

    started = await fresh_reads.prepare(
        agent,
        Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC)),
        task,
        _observation(world),
        Reader(read=slow, changed=CHANGED, unreadable=UNREADABLE, silent=SILENT, within=0.05),
        current=lambda _database, _observation: world.admitted,
    )

    assert started is False
    assert _state(database, task.id)["wait"] == "routine-retry"
    row = database.execute(
        "SELECT reason FROM routine_retries WHERE task_id=?", (task.id,)
    ).fetchone()
    assert row == (SILENT,)


async def test_a_source_whose_fresh_read_proves_its_health_records_the_failure_there(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, TimeoutError(), health="slack")

    position = source_positions.find(database, world.connection_id, "slack")
    assert position is not None and position.problem == SILENT


async def test_a_source_whose_health_its_collector_proves_records_nothing(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, TimeoutError())

    assert database.execute("SELECT COUNT(*) FROM source_positions").fetchone() == (0,)


async def test_work_that_stopped_mid_read_records_no_source_problem(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    await _prepare(agent, database, world, task, TimeoutError(), meanwhile=_stop, health="slack")

    assert source_positions.find(database, world.connection_id, "slack") is None


async def test_first_discoverys_failed_read_fails_its_run_for_its_batch_to_retry(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world, toolset="first_discovery")

    await _prepare(
        agent,
        database,
        world,
        replace(task, toolset="first_discovery"),
        Transient("The mailbox is busy."),
    )

    found = tasks.find(database, task.id)
    assert found is not None
    assert (found.status, found.result) == ("failed", fresh_reads.DISCOVERY_RETRIES)
    assert routine_recovery.retries_used(database, task.id) == 0


async def test_a_fault_that_is_no_read_error_is_raised_to_the_caller(
    agent: Agent, database: sqlite3.Connection, world: World
) -> None:
    task = _work(agent, database, world)

    with pytest.raises(KeyError):
        await _prepare(agent, database, world, task, KeyError("issue"))
