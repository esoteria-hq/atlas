"""At the first start after ESO-575 (202611271000_waiting_runs_whose_work_went_on.sql), a run
that ended waiting keeps no Run outcome once its task's work went on in a later run, as
`runs.begin` keeps it from then on, and a task's newest run still waiting keeps reading so."""

import sqlite3
import uuid
from contextlib import closing
from pathlib import Path

import pytest

from atlas.store import runs, sessions, tasks
from atlas.store.db import MIGRATIONS, migrate, open_database

CLEARS = "202611271000_waiting_runs_whose_work_went_on.sql"
NOW = 1791532800.0


def _task(database: sqlite3.Connection) -> str:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="event", model="deepseek", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Go"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Go over the apps",
        trigger="round",
        toolset="round",
        owner="engine",
        now=NOW,
    ).id


def _run(database: sqlite3.Connection, task_id: str, started: float, outcome: str) -> str:
    run_id = uuid.uuid4().hex
    task = tasks.find(database, task_id)
    assert task is not None
    database.execute(
        "INSERT INTO runs (id, session_id, task_id, trigger, toolset, surface, prompt_version,"
        " model, started_at, ended_at, ending, detail, outcome, outcome_reason)"
        " VALUES (?, ?, ?, 'round', 'round', NULL, NULL, 'deepseek', ?, ?, ?, ?, ?, ?)",
        (
            run_id,
            task.session_id,
            task_id,
            started,
            started + 1,
            "waiting" if outcome == "waiting" else "answered",
            "model" if outcome == "waiting" else None,
            outcome,
            "model" if outcome == "waiting" else "",
        ),
    )
    return run_id


@pytest.mark.no_database
def test_only_runs_whose_task_ran_again_lose_their_waiting_outcome(tmp_path: Path) -> None:
    old = tmp_path / "old-migrations"
    old.mkdir()
    for source in MIGRATIONS.iterdir():
        if source.is_file() and source.name != CLEARS:
            (old / source.name).write_bytes(source.read_bytes())
    with closing(open_database()) as database:
        migrate(database, old)
        went_on_task, held_task, held_once_task = (_task(database) for _ in range(3))
        went_on = [
            _run(database, went_on_task, NOW + minute * 60, "waiting") for minute in range(3)
        ]
        went_on.append(_run(database, went_on_task, NOW + 200, "quiet"))
        retried = [_run(database, held_task, NOW + minute * 60, "waiting") for minute in range(3)]
        once = _run(database, held_once_task, NOW, "waiting")
        database.commit()

        assert migrate(database) == [CLEARS]

        found = [runs.find(database, run_id) for run_id in [*went_on, *retried, once]]
        outcome = {run.id: run.outcome for run in found if run is not None}
    assert [outcome[run_id] for run_id in went_on] == [None, None, None, "quiet"]
    assert [outcome[run_id] for run_id in retried] == [None, None, "waiting"]
    assert outcome[once] == "waiting"
