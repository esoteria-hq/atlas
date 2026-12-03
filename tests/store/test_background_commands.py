"""Background commands a task started: followed only while their task can still be told, and a run
that failed never waits on one, so a command's news can't bring a failed run back."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.harness import task_endings
from atlas.harness.events import MessageComplete
from atlas.store import background_commands, sessions, tasks
from atlas.store.db import connect

NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _running(database: sqlite3.Connection, session_id: str, command: str) -> tasks.Task:
    """A chat task, owned by this test, that started `command` in the background."""
    sessions.create_session(database, session_id, source="chat", model="", now=NOW)
    message = sessions.add_message(database, session_id, sessions.Message("user", "Build"), now=NOW)
    task = tasks.begin(
        database,
        session_id=session_id,
        message_id=message,
        instruction="Build",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )
    background_commands.started(
        database, command, task.id, f"make {command}", None, give_up_at=NOW + 600, now=NOW
    )
    return task


def test_a_run_that_failed_doesnt_wait_on_its_background_command(
    database: sqlite3.Connection,
) -> None:
    task = _running(database, "chat", "build")

    task_endings.finished(
        database, task, MessageComplete("error", "", "The model broke."), None, now=NOW + 1
    )
    background_commands.observed(database, "build", {"status": "ended", "exit_code": 0})
    background_commands.wake(database, now=NOW + 2)

    ended = tasks.find(database, task.id)
    assert ended is not None and (ended.status, ended.wait_reason) == ("failed", None)


def test_a_run_that_completed_waits_on_its_background_command(
    database: sqlite3.Connection,
) -> None:
    task = _running(database, "chat", "build")

    task_endings.finished(database, task, MessageComplete("complete", "Building."), None, now=NOW)

    waiting = tasks.find(database, task.id)
    assert waiting is not None
    assert (waiting.status, waiting.wait_reason) == ("waiting", background_commands.WAIT)
    assert [each.command_id for each in background_commands.following(database)] == ["build"]


@pytest.mark.parametrize("ended", ["completed", "failed"])
def test_a_command_of_a_task_that_ended_is_no_longer_followed(
    database: sqlite3.Connection, ended: str
) -> None:
    task = _running(database, "chat", "build")
    _running(database, "other", "serve")

    database.execute("UPDATE tasks SET status=? WHERE id=?", (ended, task.id))

    assert [each.command_id for each in background_commands.following(database)] == ["serve"]


def test_a_command_of_a_superseded_task_is_no_longer_followed(
    database: sqlite3.Connection,
) -> None:
    task = _running(database, "chat", "build")

    database.execute("UPDATE tasks SET superseded=1 WHERE id=?", (task.id,))

    assert background_commands.following(database) == []


def test_a_token_a_command_prints_is_never_kept(database: sqlite3.Connection) -> None:
    token = "gho_FakeGitHubTokenForTests0000000000000"
    _running(database, "chat", "login")

    background_commands.observed(
        database,
        "login",
        {
            "status": "completed",
            "exit_code": 0,
            "output": f"Logged in.\n{token}\n",
            "watched": token,
        },
    )

    kept = database.execute("SELECT outcome,watched FROM background_commands").fetchone()
    assert token not in json.dumps(kept)
    assert "Logged in." in kept[0]
