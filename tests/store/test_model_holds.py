"""Work held while the model can't be called goes on once a model call works, whenever its own
run ends (`model_holds`)."""

import sqlite3
import uuid
from contextlib import closing

from atlas.store import model_holds, sessions, tasks
from atlas.store.db import connect

NOW = 1791532800.0


def _running(database: sqlite3.Connection, owner: str) -> tasks.Task:
    session = uuid.uuid4().hex
    sessions.create_session(database, session, source="event", model="gpt-6-luna", now=NOW)
    message = sessions.add_message(database, session, sessions.Message("user", "Look"), now=NOW)
    return tasks.begin(
        database,
        session_id=session,
        message_id=message,
        instruction="Look into the new Linear issue",
        trigger="event",
        toolset="connection_assessment",
        owner=owner,
        now=NOW,
    )


def test_work_held_while_its_run_went_on_goes_on_after_another_runs_call_worked() -> None:
    with closing(connect()) as database:
        task = _running(database, "a")
        model_holds.hold(database, task, "out", cause="out of credit", now=NOW, raises=False)
        model_holds.works(database, now=NOW + 1)
        tasks.finish(database, task, "waiting", now=NOW + 2, wait_reason=model_holds.MODEL)
        assert model_holds.problem(database) is None

        model_holds.try_again(database, now=NOW + 3)

        found = tasks.find(database, task.id)
        assert found is not None
        assert (found.status, found.wait_reason) == ("ready", None)
        assert model_holds.held(database) == 0


def test_sustained_model_problem_backs_off_exponentially_up_to_try_max() -> None:
    with closing(connect()) as database:
        task = _running(database, "a")
        model_holds.hold(database, task, "out", cause="out of credit", now=NOW, raises=False)
        tasks.finish(database, task, "waiting", now=NOW, wait_reason=model_holds.MODEL)

        # First probe waits TRY_EVERY (60 s) and no sooner.
        model_holds.try_again(database, now=NOW + model_holds.TRY_EVERY - 1)
        assert model_holds.held(database) == 1

        probes: list[float] = []
        clock = NOW
        end = NOW + 86_400.0
        while clock < end:
            clock += 60.0
            model_holds.try_again(database, now=clock)
            found = tasks.find(database, task.id)
            assert found is not None
            if found.status == "ready":
                probes.append(clock - NOW)
                # Simulate the worker claiming the released probe and hitting the same 402.
                claimed = tasks.claim(database, task.id, "a", now=clock)
                assert claimed is not None
                model_holds.hold(
                    database, claimed, "out", cause="out of credit", now=clock, raises=False
                )
                tasks.finish(database, claimed, "waiting", now=clock, wait_reason=model_holds.MODEL)

        # First probe happens at 60 s, then gaps widen exponentially and cap at TRY_MAX (1 h).
        assert probes[0] == model_holds.TRY_EVERY
        gaps = [b - a for a, b in zip(probes, probes[1:], strict=False)]
        assert gaps[0] > model_holds.TRY_EVERY
        assert gaps[-1] == model_holds.TRY_MAX
        assert len(probes) <= 30


def test_model_works_resets_backoff_and_releases_every_held_task() -> None:
    with closing(connect()) as database:
        first = _running(database, "a")
        second = _running(database, "b")
        model_holds.hold(database, first, "out", cause="out of credit", now=NOW, raises=False)
        tasks.finish(database, first, "waiting", now=NOW, wait_reason=model_holds.MODEL)
        model_holds.hold(database, second, "out", cause="out of credit", now=NOW + 1, raises=False)
        tasks.finish(database, second, "waiting", now=NOW + 1, wait_reason=model_holds.MODEL)

        # Back off deep into an outage, then recover.
        model_holds.noted(database, "out", cause="out of credit", now=NOW + 7200, raises=False)
        model_holds.works(database, now=NOW + 7205)

        assert model_holds.problem(database) is None
        assert model_holds.held(database) == 0

        # A later outage starts fresh at TRY_EVERY (60 s), not at TRY_MAX.
        third = _running(database, "c")
        t0 = NOW + 8000
        model_holds.hold(database, third, "out", cause="out of credit", now=t0, raises=False)
        tasks.finish(database, third, "waiting", now=t0, wait_reason=model_holds.MODEL)
        model_holds.try_again(database, now=t0 + model_holds.TRY_EVERY)
        assert model_holds.held(database) == 0
