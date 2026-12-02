"""What an engine killed mid-work leaves (a run with no ending, a model call going, a hold on
spending no call will settle) is recognised at the next start and settled as the work cut short it
was (CODING_STANDARDS.md, Running twice ends the same as running once)."""

import io
import json
import logging
import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest

from atlas import log_lines, trace_view
from atlas.api.app import create_app
from atlas.harness import run_record
from atlas.store import allowances, computer_costs, paid_calls, run_marks, runs, tasks, traces
from atlas.store.db import connect
from atlas.store.usage import Usage
from tests.store.test_notifications import card_work

RESTARTED = datetime(2026, 11, 10, 9, 0, tzinfo=UTC)


def _engine_starts_again() -> None:
    create_app(clock=lambda: RESTARTED)


@contextmanager
def _spending_for(database: sqlite3.Connection, task: tasks.Task) -> Generator[None]:
    token = allowances.execution_allowance.set(allowances.ExecutionAllowance(database, task.id))
    try:
        yield
    finally:
        allowances.execution_allowance.reset(token)


def _running(database: sqlite3.Connection, task: tasks.Task, *, now: float) -> runs.Running:
    return runs.begin(
        database,
        session_id=task.session_id,
        task_id=task.id,
        trigger=task.trigger,
        toolset=task.toolset,
        surface=None,
        prompt_version=None,
        model="gpt-6-luna",
        now=now,
    )


def test_a_run_the_engine_was_killed_during_is_not_shown_running_after_it_starts_again() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        running = _running(database, task, now=10)
        token = runs.current.set(running)
        try:
            # Killed mid-stream: neither the call nor the run is ended.
            traces.begin(database, {"model": "gpt-6-luna", "input": []}, model="gpt-6-luna", now=12)
        finally:
            runs.current.reset(token)
        finished = _running(database, task, now=5)
        runs.end(database, finished.id, ending="answered", detail=None, usage=Usage(), now=6)

        _engine_starts_again()

        run = runs.find(database, running.id)
        assert run is not None
        assert "running" not in trace_view.run_line(run)
        assert (run.ending, run.detail) == ("cancelled", run_record.ENGINE_STOPPED)
        # It ended when it last did anything, not hours later when the engine came back.
        assert run.ended_at == 12
        # Its Trace is copied to Langfuse, as every ended run's is.
        queued = database.execute(
            "SELECT 1 FROM trace_outbox WHERE what='run' AND run_id=?", (running.id,)
        ).fetchone()
        assert queued is not None
        (call,) = traces.calls(database, running.id)
        assert (call.status, call.ended_at) == ("cut", None)
        # A run that ended keeps its ending.
        ended = runs.find(database, finished.id)
        assert ended is not None and (ended.ending, ended.ended_at) == ("answered", 6)


def test_a_hold_a_killed_model_call_left_counts_as_uncertain_as_a_call_cut_short_does() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        with _spending_for(database, task):
            held = allowances.reserve(0.4)
        assert held is not None

        _engine_starts_again()

        status, settled_at = database.execute(
            "SELECT status, settled_at FROM call_allowances WHERE id=?", (held[1],)
        ).fetchone()
        assert (status, settled_at) == ("uncertain", RESTARTED.timestamp())
        # Whether it was charged isn't known, so it stays counted at what it held.
        assert allowances.totals(database, task.id) == (0, pytest.approx(0.4))


def test_a_computer_hold_no_time_window_owns_stops_counting_against_the_cap_at_start() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        allowances.set_spend_cap(database, task.id, 1.0)
        with _spending_for(database, task):
            # A process killed between holding the cloud computer's time and admitting its window.
            allowances.reserve(0.9, kind=allowances.COMPUTER, profile=database)
            with pytest.raises(allowances.AllowanceExceeded):
                allowances.reserve(0.5)

        _engine_starts_again()

        with _spending_for(database, task):
            assert allowances.reserve(0.5) is not None


@dataclass(frozen=True)
class _Hours:
    out_of_hours: bool
    machine_id: str = "m1"
    seconds: float = 60
    hour_usd: float = 0.6


def test_a_time_window_retired_out_of_hours_lets_go_of_its_hold() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        with _spending_for(database, task):
            computer_costs.admit(database, _Hours(out_of_hours=False))
        assert allowances.totals(database, task.id)[1] == pytest.approx(0.2)
        now = RESTARTED.timestamp()
        for root in computer_costs.using(database):
            computer_costs.retire_admission(database, root, now=now)
        assert allowances.totals(database, task.id)[1] == 0


SPENT = Usage(input_tokens=1200, cached_tokens=300, output_tokens=80, cost_usd=0.0125)


def _spent_then(database: sqlite3.Connection, task: tasks.Task, *, now: float) -> runs.Running:
    """A run that made one model call, which failed after spending, and one tool call that
    failed."""
    running = _running(database, task, now=now)
    token = runs.current.set(running)
    try:
        body: dict[str, object] = {
            "model": "gpt-6-luna",
            "input": [],
            "prompt_cache_key": f"x:{task.session_id}",
        }
        begun = traces.begin(database, body, model="gpt-6-luna", now=now + 1)
        traces.ended(
            begun,
            status="failed",
            output=traces.Output(),
            usage=SPENT,
            first_token_at=None,
            now=now + 2,
            error=(500, "server_error", "The model broke."),
        )
        traces.tool_called(
            database,
            call_id="call-1",
            name="Read",
            arguments="{}",
            output='{"error": "No such file."}',
            ok=False,
            summary="No such file.",
            started_at=now + 2,
            now=now + 3,
        )
    finally:
        runs.current.reset(token)
    return running


def test_a_crashed_run_carries_what_its_calls_spent_its_marks_and_one_logged_traceback() -> None:
    lines = io.StringIO()
    handler = log_lines.configure(lines, profile="dana")
    try:
        with closing(connect()) as database:
            task = card_work(database)
            running = _spent_then(database, task, now=10)
            try:
                raise RuntimeError("the loop broke")
            except RuntimeError as error:
                failure = error

            run_record.ended(
                database, running, task.id, None, superseded=False, failure=failure, now=20
            )

            run = runs.find(database, running.id)
            assert run is not None and run.ending == "crashed"
            assert run.usage == SPENT
            marks = run_marks.marks_of(database, run.id)
            assert marks.get("model_error") == 1 and marks.get("tool_failure") == 1
    finally:
        logging.getLogger().removeHandler(handler)
    crashes = [
        said
        for said in map(json.loads, lines.getvalue().splitlines())
        if said["level"] == "ERROR" and "the loop broke" in said.get("exception", "")
    ]
    assert len(crashes) == 1
    [crash] = crashes
    assert (crash["run"], crash["session"]) == (running.id, task.session_id)
    assert "RuntimeError: the loop broke" in crash["exception"]
    # Whoever catches it after knows it was logged, and logs no second traceback.
    assert run_record.logged_with_its_run(failure)


def test_a_run_the_engine_was_killed_during_carries_what_its_calls_spent_and_its_marks() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        running = _spent_then(database, task, now=10)

        _engine_starts_again()

        run = runs.find(database, running.id)
        assert run is not None and run.ending == "cancelled"
        assert run.usage == SPENT
        marks = run_marks.marks_of(database, run.id)
        assert marks.get("model_error") == 1 and marks.get("tool_failure") == 1


def _with_a_picture(database: sqlite3.Connection, running: runs.Running, *, now: float) -> None:
    """A picture GenerateImage made in the run, recorded as its paid call at $0.12."""
    token = runs.current.set(running)
    try:
        made = paid_calls.begin(
            database,
            kind="image",
            provider="OpenAI",
            model="gpt-image-2",
            words="A blue notebook.",
            now=now,
        )
        paid_calls.answered(made, made="a 1024x1024 PNG", usage=Usage(cost_usd=0.12), now=now + 1)
    finally:
        runs.current.reset(token)


def test_a_crashed_or_killed_runs_total_is_its_model_calls_alone_as_an_ended_runs_is() -> None:
    with closing(connect()) as database:
        task = card_work(database)
        crashed = _spent_then(database, task, now=10)
        _with_a_picture(database, crashed, now=13)
        killed = _spent_then(database, task, now=30)
        _with_a_picture(database, killed, now=33)

        run_record.ended(
            database, crashed, task.id, None, superseded=False, failure=RuntimeError("x"), now=20
        )
        _engine_starts_again()

        for running in (crashed, killed):
            run = runs.find(database, running.id)
            # The picture's cost is in its Trace, `atlas cost` and the spend alarm, not the run's
            # line, which totals its model calls (docs/guides/harness/traces.md).
            assert run is not None and run.usage == SPENT
