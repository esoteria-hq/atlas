"""The user's routines reach a run as the <automation_status> reminder, sent only when it differs
from the last copy."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from zoneinfo import ZoneInfo

import pytest

from atlas.harness.chat_instructions import routines_now
from atlas.source_evidence import ContextNote
from atlas.store import routines, tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, StoredNote, add_message, create_session

NOW = 1_791_558_000.0
BERLIN = ZoneInfo("Europe/Berlin")
PROMPT = "Your routines are in the latest <automation_status> reminder; with none, you have none."


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        yield database


def _routine(database: sqlite3.Connection) -> routines.Routine:
    return routines.save(
        database,
        routine_id="weekly",
        name="Weekly pipeline",
        instruction="Summarise the pipeline every Monday",
        schedule="0 17 * * 1",
        timezone="Europe/Berlin",
        enabled=True,
        next_at=NOW + 3 * 86400,
        now=NOW,
        trigger_json='{"kind": "schedule", "cron": "0 17 * * 1"}',
    )


def _run(database: sqlite3.Connection, name: str, at: float) -> tasks.Task:
    create_session(database, name, source="job", model="gpt-6-luna", now=at)
    message_id = add_message(database, name, Message("user", "Run it"), now=at)
    run = tasks.begin(
        database,
        session_id=name,
        message_id=message_id,
        instruction="Run it",
        trigger="job",
        toolset="routine",
        owner="test",
        now=at,
    )
    database.execute(
        "INSERT INTO routine_runs (routine_id,task_id,scheduled_at,occurrence) VALUES (?,?,?,?)",
        ("weekly", run.id, at, name),
    )
    return run


def _heard(reminder: str) -> list[Message]:
    note = ContextNote("", {}, reminder).evidence_text()
    return [Message("user", "Hi", notes=(StoredNote(evidence=note),))]


def test_a_line_says_its_next_run_and_how_its_last_run_went(
    database: sqlite3.Connection,
) -> None:
    _routine(database)
    done = _run(database, "first", NOW)
    tasks.finish(database, done, "completed", now=NOW + 60)
    own = _run(database, "second", NOW + 3600)

    status = routines_now(database, PROMPT, zone=BERLIN, running=own.id)

    assert status == (
        "<automation_status>\n"
        "Current routines and their runtime status. This snapshot is authoritative for this turn "
        "and supersedes earlier routine status reminders.\n"
        "- Weekly pipeline (weekly) [on]: schedule 0 17 * * 1; next run Mon 12 Oct 2026, 17:00 "
        "CEST; last run Fri 09 Oct 2026, 17:00 CEST (succeeded)\n"
        "</automation_status>"
    )
    assert "running now (started Fri 09 Oct 2026, 18:00 CEST)" in routines_now(
        database, PROMPT, zone=BERLIN
    )


def test_it_is_sent_only_when_it_differs_from_the_last_one_heard(
    database: sqlite3.Connection,
) -> None:
    assert routines_now(database, PROMPT, zone=BERLIN) == ""
    _routine(database)
    status = routines_now(database, PROMPT, zone=BERLIN)

    assert "never run" in status
    assert routines_now(database, PROMPT, _heard(status), zone=BERLIN) == ""
    database.execute("DELETE FROM routines")
    gone = routines_now(database, PROMPT, _heard(status), zone=BERLIN)
    assert gone.endswith("\nNo current routines.\n</automation_status>")
    assert routines_now(database, "## Time", zone=BERLIN) == ""
