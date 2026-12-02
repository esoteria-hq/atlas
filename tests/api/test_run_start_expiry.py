"""The start of a run of Atlas's own work goes 7 days after the run ended, its texts with it unless
another run or call names them; one that failed or was flagged stays as long as its work, and the
user's chats keep every start. A whole-run Rerun of a run whose start went says why; a single
call's Rerun, which reads only the call, still works
(docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md)."""

import sqlite3
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from atlas import rerun, rerun_run
from atlas.api import finished_work_expiry
from atlas.store import run_marks, runs, tasks, trace_outbox, traces
from atlas.store.db import connect
from atlas.store.finished_work import KEEP_DAYS, START_KEEP_DAYS
from atlas.store.sessions import Message, Source, add_message, create_session
from atlas.store.usage import Usage
from tests.fakes.fake_openai import FakeOpenAI

pytestmark = pytest.mark.anyio

DAY = 86400.0
NOW = 1_800_000_000.0
SHARED = "You are Atlas, working for Dana."
CATALOG = '{"tools": ["gmail_read", "SendToUser"]}'


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    database = connect()
    try:
        yield database
    finally:
        database.close()


def _run(
    database: sqlite3.Connection,
    *,
    ended_days_ago: float,
    source: Source = "event",
    words: str = "Priya wrote about pricing",
    ending: runs.Ending = "answered",
    parent: str | None = None,
) -> str:
    """A run that began from a start (memory's words, its history, the tool catalog), made one
    traced model call and one tool call, and ended `ended_days_ago`; its id."""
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
        toolset="child" if parent else source,
        parent_id=parent,
        owner="test",
        now=at,
    )
    start = runs.Start(
        message_id,
        [],
        {"USER.md": SHARED},
        {"messages": [{"id": message_id, "content": words}], "catalog": CATALOG},
    )
    run = runs.begin(
        database,
        session_id=session_id,
        task_id=task.id,
        trigger=source,
        toolset=source,
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=at,
        start=start,
    )
    token = runs.current.set(run)
    try:
        traces.begin(
            None,
            {
                "model": "gpt-6-luna",
                "instructions": SHARED,
                "input": [{"role": "user", "content": words}],
            },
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
    runs.end(database, run.id, ending=ending, detail=None, usage=Usage(), now=at)
    trace_outbox.copied(database, run.id, at=at)
    database.execute("UPDATE tasks SET status='completed', updated_at=? WHERE id=?", (at, task.id))
    database.commit()
    return run.id


async def _forget_starts(database: sqlite3.Connection, *, now: float = NOW) -> int:
    return await finished_work_expiry.forget_starts(database, now=now)


def _texts_saying(database: sqlite3.Connection, words: str) -> int:
    return int(
        database.execute(
            "SELECT count(*) FROM trace_texts WHERE text LIKE ?", (f"%{words}%",)
        ).fetchone()[0]
    )


def _trace_counts(database: sqlite3.Connection, run_id: str) -> tuple[int, ...]:
    """How many model calls, tool calls and call texts the run's Trace holds."""
    return tuple(
        int(database.execute(sql, (run_id,)).fetchone()[0])
        for sql in (
            "SELECT count(*) FROM trace_calls WHERE run_id = ?",
            "SELECT count(*) FROM trace_tool_calls WHERE run_id = ?",
            "SELECT count(*) FROM trace_call_texts WHERE call_id IN"
            " (SELECT id FROM trace_calls WHERE run_id = ?)",
        )
    )


async def test_an_atlas_runs_start_goes_a_week_after_it_ended_and_the_texts_only_it_named(
    database: sqlite3.Connection,
) -> None:
    old = _run(database, ended_days_ago=START_KEEP_DAYS + 1, words="Priya wrote about pricing")
    calls = _trace_counts(database, old)
    assert _texts_saying(database, '"content": "Priya wrote about pricing"}]') == 1

    assert await _forget_starts(database) == 1

    assert runs.start_of(database, old) is None
    assert (
        database.execute("SELECT count(*) FROM run_texts WHERE run_id = ?", (old,)).fetchone()[0]
        == 0
    )
    # The history only its start held goes; memory's words, which its call sent too, stay.
    assert _texts_saying(database, '"content": "Priya wrote about pricing"}]') == 0
    assert _texts_saying(database, SHARED) == 1
    # Its model and tool calls stay until the work itself expires.
    assert _trace_counts(database, old) == calls
    [call] = traces.calls(database, old)
    assert traces.sent(database, call.id)["instructions"] == SHARED
    assert runs.find(database, old) is not None
    # Running again finds nothing more to forget.
    assert await _forget_starts(database) == 0


async def test_a_text_another_runs_start_names_stays(database: sqlite3.Connection) -> None:
    old = _run(database, ended_days_ago=START_KEEP_DAYS + 3)
    young = _run(database, ended_days_ago=1)

    await _forget_starts(database)

    assert runs.start_of(database, old) is None
    start = runs.start_of(database, young)
    assert start is not None and start.state["catalog"] == CATALOG
    assert start.memory == {"USER.md": SHARED}


async def test_an_atlas_runs_start_younger_than_a_week_stays(database: sqlite3.Connection) -> None:
    young = _run(database, ended_days_ago=START_KEEP_DAYS - 1)

    assert await _forget_starts(database) == 0

    assert runs.start_of(database, young) is not None


@pytest.mark.parametrize("ending", ["failed", "crashed"])
async def test_a_failed_runs_start_stays_as_long_as_its_work(
    database: sqlite3.Connection, ending: runs.Ending
) -> None:
    failed = _run(database, ended_days_ago=KEEP_DAYS - 1, ending=ending)

    assert await _forget_starts(database) == 0

    assert runs.start_of(database, failed) is not None


@pytest.mark.parametrize(
    "mark", [run_marks.THUMBS, "corrected", run_marks.TEST_SET, "stalled", "length"]
)
async def test_a_run_a_person_marked_or_that_went_wrong_keeps_its_start_as_long_as_its_work(
    database: sqlite3.Connection, mark: str
) -> None:
    marked = _run(database, ended_days_ago=KEEP_DAYS - 1)
    run_marks.mark(database, marked, mark, 1, now=NOW)

    assert await _forget_starts(database) == 0

    assert runs.start_of(database, marked) is not None


@pytest.mark.parametrize("mark", ["model_error", "tool_failure", "stopped"])
async def test_a_run_that_hit_a_retried_error_or_a_failed_tool_and_ended_normally_loses_its_start(
    database: sqlite3.Connection, mark: str
) -> None:
    marked = _run(database, ended_days_ago=START_KEEP_DAYS + 1)
    run_marks.mark(database, marked, mark, 1, now=NOW)

    assert await _forget_starts(database) == 1

    assert runs.start_of(database, marked) is None


async def test_a_stuck_runs_start_stays_as_long_as_its_work(database: sqlite3.Connection) -> None:
    stuck = _run(database, ended_days_ago=KEEP_DAYS - 1)
    runs.concluded(database, stuck, "stuck", "Waiting on the user's sign-in")

    assert await _forget_starts(database) == 0

    assert runs.start_of(database, stuck) is not None


async def test_a_run_a_test_sets_rerun_used_keeps_its_start(database: sqlite3.Connection) -> None:
    used = _run(database, ended_days_ago=KEEP_DAYS - 1)
    trace_outbox.experiment(database, used, uuid.uuid4().hex, now=NOW)

    assert await _forget_starts(database) == 0

    assert runs.start_of(database, used) is not None


async def test_a_chat_runs_start_never_goes(database: sqlite3.Connection) -> None:
    chat = _run(database, ended_days_ago=400, source="chat")
    compose = _run(database, ended_days_ago=400, source="compose")
    # A Subagent's session is a job's, but the chat that assigned it makes its work the user's.
    chat_task = database.execute("SELECT task_id FROM runs WHERE id = ?", (chat,)).fetchone()[0]
    subagent = _run(database, ended_days_ago=400, source="job", parent=chat_task)

    assert await _forget_starts(database) == 0

    assert all(runs.start_of(database, run) is not None for run in (chat, compose, subagent))


async def test_a_whole_rerun_of_a_run_whose_start_went_says_why_and_one_call_still_reruns(
    database: sqlite3.Connection, fake_openai: FakeOpenAI, tmp_path: Path
) -> None:
    old = _run(database, ended_days_ago=START_KEEP_DAYS + 1)
    await _forget_starts(database)

    with pytest.raises(rerun_run.NotRerunnable, match=f"kept {START_KEEP_DAYS} days"):
        await rerun_run.whole(database, old, fake_openai.client(), home=tmp_path / "rerun")

    fake_openai.reply("Priya asked about pricing again.")
    again = await rerun.call(database, old, 1, fake_openai.client())
    assert again.now == "Priya asked about pricing again." and again.exact
    assert fake_openai.requests[-1]["instructions"] == SHARED
