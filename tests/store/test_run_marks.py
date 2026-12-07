"""The flags a run's Trace raises as it ends count the run's own model calls, never a side call
made beside it (a title, Auto Review)."""

import sqlite3
from contextlib import closing

from atlas.store import runs, traces
from atlas.store.db import connect
from atlas.store.usage import Usage
from tests.store.run_traces import call_of, marks_as_it_ends
from tests.store.test_notifications import card_work


def _run(database: sqlite3.Connection) -> runs.Running:
    task = card_work(database)
    return runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=10,
    )


def _call(
    database: sqlite3.Connection,
    running: runs.Running,
    status: traces.CallStatus,
    *,
    runs_own: bool,
    error_code: str | None = None,
) -> None:
    traces.ended(
        call_of(running, runs_own=runs_own, now=11),
        status=status,
        output=traces.Output(),
        usage=Usage(),
        first_token_at=None,
        now=12,
        error=(None, error_code, "it went wrong") if status == "failed" else None,
    )


def test_a_side_call_cut_short_does_not_mark_its_run_corrected() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, "answered", runs_own=True)
        _call(database, running, "cut", runs_own=False)

        assert marks_as_it_ends(running, "answered", now=20) == {}


def test_a_side_call_that_failed_or_stopped_at_its_length_marks_nothing() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, "failed", runs_own=False)
        _call(
            database, running, "failed", runs_own=False, error_code="incomplete:max_output_tokens"
        )
        _call(database, running, "answered", runs_own=True)

        assert marks_as_it_ends(running, "answered", now=20) == {}


def test_the_runs_own_call_that_failed_or_stopped_at_its_length_marks_it() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, "failed", runs_own=True)
        _call(database, running, "failed", runs_own=True, error_code="incomplete:max_output_tokens")

        assert marks_as_it_ends(running, "failed", now=20) == {"model_error": 1, "length": 1}
