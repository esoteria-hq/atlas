"""The hourly memory upkeep and the weekly skill review as jobs (`api.upkeep_jobs`), each looked
for by its own worker on a clock the test moves, with no engine started."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from atlas.api import upkeep_jobs
from atlas.config import language_model
from atlas.connections.reach import Using
from atlas.harness.memory_upkeep import GLANCE_CALLS_A_RUN, GLANCES_AT_ONCE, MemoryUpkeep
from atlas.harness.openai_transport import OpenAITransport
from atlas.integrations.providers import Providers
from atlas.memory.store import convert_old_files
from atlas.proactive.worker import Worker
from atlas.store import glances, jobs
from atlas.store.db import connect
from atlas.store.glances import NewGlance
from tests.api.memory_calls import entries_on_disk
from tests.api.memory_upkeep_calls import answered_learning, upkeep_calls
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.side_calls import is_memory_upkeep_call

HOUR = 3600.0
WEEK = timedelta(days=7).total_seconds()


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(datetime(2026, 11, 6, 9, 0, tzinfo=UTC))


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


@pytest.fixture
def transport(fake_openai: FakeOpenAI, database: sqlite3.Connection) -> OpenAITransport:
    return OpenAITransport(
        fake_openai.client(), model=language_model().model, profile="dana", database=database
    )


@pytest.fixture
def upkeep(database: sqlite3.Connection, transport: OpenAITransport, clock: MovableClock) -> Worker:
    convert_old_files()
    return upkeep_jobs.memory_upkeep(
        Using(database, Providers(), clock),
        MemoryUpkeep(database, transport, effort="low", clock=clock),
    )


def _runs(database: sqlite3.Connection, job_id: str) -> list[jobs.JobRun]:
    return [run for run in jobs.job_runs(database) if run.job_id == job_id]


def _the_user_said(database: sqlite3.Connection, words: str) -> None:
    database.execute(
        "INSERT INTO sessions(id,source,model,started_at,last_activity_at,message_count)"
        " VALUES('chat','chat','gpt-6-luna',1,1,1)"
    )
    (message,) = database.execute(
        "INSERT INTO messages(session_id,role,content,created_at) VALUES('chat','user',?,1)"
        " RETURNING id",
        (words,),
    ).fetchone()
    database.execute(
        "INSERT INTO tasks(id,session_id,message_id,instruction,trigger,toolset,status,"
        "created_at,updated_at) VALUES('task-chat','chat',?,?,'chat','chat','completed',1,1)",
        (message, words),
    )
    database.commit()


def _stuck_cards(database: sqlite3.Connection) -> list[tuple[str, str]]:
    rows = database.execute(
        "SELECT c.title, s.reason FROM execution_cards c JOIN stuck_cards s ON s.task_id=c.task_id"
        " WHERE c.origin_kind='follow' AND c.origin_id LIKE 'job:%'"
    )
    return [(str(title), str(reason)) for title, reason in rows]


@pytest.mark.anyio
async def test_a_day_of_failed_upkeep_runs_makes_one_stuck_card_saying_what_atlas_cant_do(
    fake_openai: FakeOpenAI, clock: MovableClock, database: sqlite3.Connection, upkeep: Worker
) -> None:
    _the_user_said(database, "Call me Viv")
    started = clock().timestamp()

    while clock().timestamp() - started < 24 * HOUR:
        fake_openai.fail(400, when=is_memory_upkeep_call)
        await upkeep.look()
        assert _stuck_cards(database) == []
        clock.now = datetime.fromtimestamp(
            jobs.find_job(database, "memory.upkeep").next_run_at, UTC
        )
    fake_openai.fail(400, when=is_memory_upkeep_call)
    await upkeep.look()

    [(title, reason)] = _stuck_cards(database)
    assert title == "Atlas can't keep learning from what you tell it"
    assert "Connectors" not in reason
    assert "reads everything you said since" in reason


@pytest.mark.anyio
async def test_a_memory_file_holding_text_outside_its_sections_is_waited_out_skipping_nothing_said(
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    database: sqlite3.Connection,
    upkeep: Worker,
    isolated_home: Path,
) -> None:
    _the_user_said(database, "Our pricing is $50 a seat")
    memory = isolated_home / "memories" / "MEMORY.md"
    as_written = memory.read_text()
    memory.write_text(as_written + "\na line appended outside every section\n")

    await upkeep.look()

    [run] = _runs(database, "memory.upkeep")
    assert (run.status, run.summary) == ("ok", {"outside_memory": 1})
    assert fake_openai.side_requests == []

    memory.write_text(as_written)
    pricing = answered_learning(
        "Our pricing is $50 a seat", "Pricing is $50 a seat", kind="fact", section="facts"
    )
    fake_openai.reply({"learnings": [pricing]}, when=is_memory_upkeep_call)
    clock.now += timedelta(seconds=HOUR)
    await upkeep.look()

    assert entries_on_disk(isolated_home, "MEMORY.md") == ["Pricing is $50 a seat"]


def _glances_read(fake_openai: FakeOpenAI) -> list[list[str]]:
    return [
        [shown["id"] for shown in json.loads(call["input"][0]["content"])["glances"]]
        for call in upkeep_calls(fake_openai)
    ]


@pytest.mark.anyio
async def test_a_backlog_of_glances_past_one_runs_calls_is_carried_on_by_the_next_hours_run(
    fake_openai: FakeOpenAI, clock: MovableClock, database: sqlite3.Connection, upkeep: Worker
) -> None:
    long = "x" * (GLANCES_AT_ONCE * 3 // 4)
    backlog = [f"g-{n}" for n in range(GLANCE_CALLS_A_RUN + 1)]
    glances.keep(
        database,
        [
            NewGlance(
                id_, "mac-1", 1.0, "2026-11-06", "WhatsApp", "net.whatsapp", "Dana", None, long
            )
            for id_ in backlog
        ],
        now=clock().timestamp(),
    )
    for _ in backlog:
        fake_openai.reply({"learnings": []}, when=is_memory_upkeep_call)

    await upkeep.look()

    [run] = _runs(database, "memory.upkeep")
    assert (run.status, run.summary["glances"]) == ("ok", GLANCE_CALLS_A_RUN)
    assert _glances_read(fake_openai) == [[id_] for id_ in backlog[:-1]]

    clock.now += timedelta(seconds=HOUR)
    await upkeep.look()

    assert _glances_read(fake_openai) == [[id_] for id_ in backlog]
