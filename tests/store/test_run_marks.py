"""The flags a run's Trace raises as it ends count the run's own model calls, never a side call
made beside it (a title, Auto Review)."""

import sqlite3
from contextlib import closing

from atlas.store import run_marks, runs, traces
from atlas.store.db import connect
from atlas.store.usage import Usage
from tests.store.test_notifications import card_work

PROFILE = "dana"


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
    scope: str,
    status: traces.CallStatus,
    *,
    error_code: str | None = None,
) -> None:
    token = runs.current.set(running)
    try:
        body: dict[str, object] = {
            "model": "gpt-6-luna",
            "input": [],
            "prompt_cache_key": f"{PROFILE}:{scope}",
        }
        begun = traces.begin(database, body, model="gpt-6-luna", now=11)
    finally:
        runs.current.reset(token)
    traces.ended(
        begun,
        status=status,
        output=traces.Output(),
        usage=Usage(),
        first_token_at=None,
        now=12,
        error=(None, error_code, "it went wrong") if status == "failed" else None,
    )


def _marks_as_it_ends(
    database: sqlite3.Connection, running: runs.Running, ending: runs.Ending
) -> dict[str, float]:
    runs.end(database, running.id, ending=ending, detail=None, usage=Usage(), now=20)
    run = runs.find(database, running.id)
    assert run is not None
    run_marks.flag(database, run, now=20)
    return run_marks.marks_of(database, run.id)


def test_a_side_call_cut_short_does_not_mark_its_run_corrected() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, running.session_id, "answered")
        _call(database, running, "auto_review", "cut")

        assert _marks_as_it_ends(database, running, "answered") == {}


def test_a_side_call_that_failed_or_stopped_at_its_length_marks_nothing() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, "title", "failed")
        _call(database, running, "auto_review", "failed", error_code="incomplete:max_output_tokens")
        _call(database, running, running.session_id, "answered")

        assert _marks_as_it_ends(database, running, "answered") == {}


def test_the_runs_own_call_that_failed_or_stopped_at_its_length_marks_it() -> None:
    with closing(connect()) as database:
        running = _run(database)
        _call(database, running, running.session_id, "failed")
        _call(
            database,
            running,
            running.session_id,
            "failed",
            error_code="incomplete:max_output_tokens",
        )

        assert _marks_as_it_ends(database, running, "failed") == {"model_error": 1, "length": 1}
