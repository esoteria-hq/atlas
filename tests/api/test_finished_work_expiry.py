"""Atlas's own finished work expiring in the engine: an expired session goes as the user's Delete
takes a chat, with its messages, tasks, steps, runs and Trace, while what outlives it (a memory
line's origin, What Atlas did's Rolodex rows) still reads as before."""

import sqlite3
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime

import pytest

from atlas import config
from atlas.api import finished_work_expiry
from atlas.api.live_sessions import LiveSessions
from atlas.api.memory_origin import Origins
from atlas.connections.reach import Using
from atlas.harness.agent import Agent
from atlas.integrations.providers import Providers
from atlas.store import (
    rolodex_readings,
    routines,
    runs,
    tasks,
    trace_outbox,
    traces,
    trail,
    trail_rolodex,
)
from atlas.store.db import connect
from atlas.store.event_numbers import StoredEventNumbers
from atlas.store.routines import HISTORY_RUNS
from atlas.store.sessions import Message, Source, add_message, create_session
from atlas.store.usage import Usage

pytestmark = pytest.mark.anyio

DAY = 86400.0
NOW = 1_800_000_000.0
SHARED = "You are Atlas, working for Dana."


@pytest.fixture
async def engine() -> AsyncIterator[tuple[sqlite3.Connection, Agent, LiveSessions]]:
    database = connect()
    agent = Agent(database, None, language_model=config.language_model(), profile="dana")
    try:
        yield database, agent, LiveSessions(numbers=StoredEventNumbers(database))
    finally:
        await agent.aclose()
        database.close()


def _work(
    database: sqlite3.Connection,
    *,
    ended_days_ago: float,
    source: Source = "event",
    toolset: str = "wake_up",
    words: str = "Acme's renewal moved to Friday",
) -> tuple[str, str, str]:
    """A session whose task ran once, traced, and ended `ended_days_ago`: (session, task, run)."""
    at = NOW - ended_days_ago * DAY
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source=source, model="gpt-6-luna", now=at)
    message_id = add_message(database, session_id, Message("user", words), now=at)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction=words,
        trigger=source,
        toolset=toolset,
        owner="test",
        now=at,
    )
    database.execute(
        "INSERT INTO task_steps VALUES (?, 'call-1', 'gmail_read', '{}', 'completed', ?)",
        (task.id, words),
    )
    run = runs.begin(
        database,
        session_id=session_id,
        task_id=task.id,
        trigger=source,
        toolset=toolset,
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=at,
    )
    token = runs.current.set(run)
    try:
        traces.begin(
            None,
            {"instructions": SHARED, "input": [{"role": "user", "content": words}]},
            model="gpt-6-luna",
            now=at,
        )
        traces.tool_called(
            database,
            call_id="call-1",
            name="gmail_read",
            arguments="{}",
            output=words,
            ok=True,
            summary="Read the email",
            started_at=at,
            now=at,
        )
    finally:
        runs.current.reset(token)
    runs.end(database, run.id, ending="answered", detail=None, usage=Usage(), now=at)
    trace_outbox.copied(database, run.id, at=at)
    database.execute("UPDATE tasks SET status='completed', updated_at=? WHERE id=?", (at, task.id))
    return session_id, task.id, run.id


async def _expire(engine: tuple[sqlite3.Connection, Agent, LiveSessions]) -> int:
    database, agent, sessions = engine
    using = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))
    return await finished_work_expiry.expire(database, agent, sessions, None, using=using, now=NOW)


def _count(database: sqlite3.Connection, sql: str, *args: object) -> int:
    return int(database.execute(sql, args).fetchone()[0])


async def test_expired_work_goes_with_its_messages_tasks_steps_runs_and_trace(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    old, old_task, old_run = _work(database, ended_days_ago=45, words="Priya wrote about pricing")
    chat, _, chat_run = _work(
        database, ended_days_ago=400, source="chat", toolset="chat", words="Draft the Acme note"
    )

    assert await _expire(engine) == 1

    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", old) == 0
    assert _count(database, "SELECT count(*) FROM messages WHERE session_id = ?", old) == 0
    assert (
        _count(database, "SELECT count(*) FROM messages_fts WHERE messages_fts MATCH 'Priya'") == 0
    )
    assert _count(database, "SELECT count(*) FROM tasks WHERE id = ?", old_task) == 0
    assert _count(database, "SELECT count(*) FROM task_steps WHERE task_id = ?", old_task) == 0
    assert _count(database, "SELECT count(*) FROM runs WHERE id = ?", old_run) == 0
    assert _count(database, "SELECT count(*) FROM trace_calls WHERE run_id = ?", old_run) == 0
    assert _count(database, "SELECT count(*) FROM trace_tool_calls WHERE run_id = ?", old_run) == 0
    assert _count(database, "SELECT count(*) FROM trace_texts WHERE text LIKE '%Priya%'") == 0
    assert _count(database, "SELECT count(*) FROM trace_outbox WHERE run_id = ?", old_run) == 0
    assert _count(database, "SELECT count(*) FROM trace_copies WHERE trace_id = ?", old_run) == 0
    # Its copy in Langfuse goes too, as a deleted chat's does.
    assert _count(database, "SELECT count(*) FROM trace_outbox WHERE what = 'delete'") == 1

    # The user's chat, however old, keeps its Trace, the text they shared among it.
    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", chat) == 1
    call = traces.calls(database, chat_run)[0]
    assert traces.sent(database, call.id)["instructions"] == SHARED
    assert _count(database, "SELECT count(*) FROM trace_texts WHERE text LIKE '%Acme note%'") == 1


async def test_running_it_again_ends_the_same(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    _work(engine[0], ended_days_ago=45)

    assert await _expire(engine) == 1
    assert await _expire(engine) == 0


async def test_work_from_the_last_30_days_stays(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    recent, _, _ = _work(engine[0], ended_days_ago=10)

    assert await _expire(engine) == 0
    assert _count(engine[0], "SELECT count(*) FROM messages WHERE session_id = ?", recent) == 1


async def test_a_memory_line_expired_work_wrote_still_says_where_it_came_from(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    session_id, _, _ = _work(database, ended_days_ago=45)
    before = Origins(database).of_session(session_id)

    await _expire(engine)

    assert Origins(database).of_session(session_id) == before
    assert before.reader == "Atlas's own work"


async def test_what_atlas_did_keeps_the_rolodex_readings_of_expired_work(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    for well in (True, False):
        _, task_id, _ = _work(database, ended_days_ago=45, source="job", toolset="rolodex_reading")
        rolodex_readings.record(
            database, "nightly", task_id, day="2026-12-01", now=NOW - 45 * DAY, mac_on_line=False
        )
        if not well:
            database.execute("UPDATE tasks SET status='failed' WHERE id=?", (task_id,))
    before = trail_rolodex.readings(database)

    assert await _expire(engine) == 2

    assert trail_rolodex.readings(database) == before
    assert {entry.id for entry in before} == {"inbox:2026-12-01:ok", "inbox:2026-12-01:failed"}


async def test_what_the_first_fill_spent_in_all_outlives_its_readings_tasks(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    """`first_fill_usd` is what the first fill may spend in all: its readings' tasks going after
    30 days never gives it back."""
    database = engine[0]
    for spent in (1.5, 2.25):
        _, task_id, _ = _work(database, ended_days_ago=45, source="job", toolset="rolodex_reading")
        database.execute("UPDATE tasks SET spent_usd = ? WHERE id = ?", (spent, task_id))
        rolodex_readings.record(
            database, "first_fill", task_id, day="2026-12-01", now=NOW - 45 * DAY, mac_on_line=False
        )

    assert await _expire(engine) == 2

    assert rolodex_readings.spent(database, "first_fill") == 3.75


async def test_what_atlas_did_keeps_a_routines_quiet_runs_that_expired(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    routine_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO routines (id, name, instruction, timezone, created_at)"
        " VALUES (?, 'Mail watch', 'Tell me about new mail', 'UTC', ?)",
        (routine_id, NOW - 400 * DAY),
    )
    for number in range(HISTORY_RUNS + 1):
        days_ago = 100 - number
        _, task_id, _ = _work(database, ended_days_ago=days_ago, source="job", toolset="routine")
        database.execute(
            "UPDATE tasks SET result = 'No new mail, nothing to report' WHERE id = ?", (task_id,)
        )
        database.execute(
            "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence)"
            " VALUES (?, ?, ?, ?)",
            (routine_id, task_id, NOW - days_ago * DAY, f"occurrence-{number}"),
        )
    before = trail.routine_runs(database)

    assert await _expire(engine) == 1

    # An expired run's session goes with it, and so the work area it read through it; the rest of
    # what the record says stays.
    after = trail.routine_runs(database)
    assert [replace(e, session_id=None) for e in after] == [
        replace(e, session_id=None) for e in before
    ]
    assert len(routines.runs(database, routine_id)) == HISTORY_RUNS


async def test_a_routines_expired_quiet_run_goes_with_its_cards_progress(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    """A routine run keeps its progress beside its card (`routine_progress`); the run expiring
    takes both, where the database once refused the delete and every later pass failed on it."""
    database = engine[0]
    routine_id = uuid.uuid4().hex
    database.execute(
        "INSERT INTO routines (id, name, instruction, timezone, created_at)"
        " VALUES (?, 'Mail watch', 'Tell me about new mail', 'UTC', ?)",
        (routine_id, NOW - 400 * DAY),
    )
    task_ids: list[str] = []
    for number in range(HISTORY_RUNS + 1):
        days_ago = 100 - number
        _, task_id, _ = _work(database, ended_days_ago=days_ago, source="job", toolset="routine")
        database.execute(
            "INSERT INTO execution_cards (task_id, routine_id, title, scheduled_at)"
            " VALUES (?, ?, 'Mail watch', ?)",
            (task_id, routine_id, NOW - days_ago * DAY),
        )
        database.execute(
            "INSERT INTO routine_progress (task_id, progress_json, quiet) VALUES (?, '{}', 1)",
            (task_id,),
        )
        database.execute(
            "INSERT INTO routine_runs (routine_id, task_id, scheduled_at, occurrence)"
            " VALUES (?, ?, ?, ?)",
            (routine_id, task_id, NOW - days_ago * DAY, f"occurrence-{number}"),
        )
        task_ids.append(task_id)

    assert await _expire(engine) == 1

    oldest = task_ids[0]
    assert _count(database, "SELECT count(*) FROM tasks WHERE id = ?", oldest) == 0
    assert _count(database, "SELECT count(*) FROM execution_cards WHERE task_id = ?", oldest) == 0
    assert _count(database, "SELECT count(*) FROM routine_progress WHERE task_id = ?", oldest) == 0
    assert _count(database, "SELECT count(*) FROM routine_progress") == HISTORY_RUNS


async def test_work_the_database_refuses_to_let_go_is_skipped_and_the_rest_goes(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    stuck, stuck_task, _ = _work(database, ended_days_ago=50)
    other, _, _ = _work(database, ended_days_ago=45)
    database.execute(
        "CREATE TEMP TRIGGER refuse BEFORE DELETE ON tasks WHEN old.id = '"
        + stuck_task
        + "' BEGIN SELECT RAISE(ABORT, 'refused'); END"
    )

    assert await _expire(engine) == 1

    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", other) == 0
    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", stuck) == 1
    database.execute("DROP TRIGGER refuse")
    assert await _expire(engine) == 1
    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", stuck) == 0


async def test_work_the_database_refused_stays_out_of_the_next_passes_way(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    """The oldest work comes first, so work refused once would fill every later pass ahead of
    the rest; the loop's passes leave it out."""
    database, agent, sessions = engine
    stuck, stuck_task, _ = _work(database, ended_days_ago=50)
    other, _, _ = _work(database, ended_days_ago=45)
    database.execute(
        "CREATE TEMP TRIGGER refuse BEFORE DELETE ON tasks WHEN old.id = '"
        + stuck_task
        + "' BEGIN SELECT RAISE(ABORT, 'refused'); END"
    )
    using = Using(database, Providers(), lambda: datetime.fromtimestamp(NOW, UTC))
    skipped: set[str] = set()

    async def one_at_a_time() -> int:
        return await finished_work_expiry.expire(
            database, agent, sessions, None, using=using, now=NOW, limit=1, skipped=skipped
        )

    assert await one_at_a_time() == 0
    assert skipped == {stuck}
    assert await one_at_a_time() == 1
    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", other) == 0
    assert _count(database, "SELECT count(*) FROM sessions WHERE id = ?", stuck) == 1


async def test_an_expired_worth_researchs_source_material_is_emptied_its_refs_kept(
    engine: tuple[sqlite3.Connection, Agent, LiveSessions],
) -> None:
    database = engine[0]
    session_id, _, _ = _work(database, ended_days_ago=45, source="job", toolset="financial")
    database.execute(
        "INSERT INTO financial_evidence (session_id, call_id, content, observed_at, refs)"
        " VALUES (?, 'call-1', 'Acme paid $12,000 for the renewal', ?, '[\"stripe:inv_1\"]')",
        (session_id, NOW - 45 * DAY),
    )

    await _expire(engine)

    assert database.execute(
        "SELECT content, refs FROM financial_evidence WHERE session_id = ?", (session_id,)
    ).fetchall() == [("", '["stripe:inv_1"]')]
