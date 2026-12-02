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
    """A run meets the problem and is held while still going; before it ends, another run's call
    works and clears the problem, letting go only work already waiting. Before, nothing let this
    one go: with no problem kept, the next pass and the next working call both looked no
    further."""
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
