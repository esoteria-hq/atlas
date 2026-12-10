"""What a run's task waits on once the run ended: a question the run asked comes before the
approval cards it left waiting, which wait on their own."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.harness import task_endings
from atlas.harness.events import MessageComplete
from atlas.store import action_reviews, approvals, sessions, tasks
from atlas.store.db import connect

NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _routine_run_with_a_waiting_card(database: sqlite3.Connection) -> tasks.Task:
    sessions.create_session(database, "routine", source="job", model="", now=NOW)
    message = sessions.add_message(
        database, "routine", sessions.Message("user", "Chase the renewals"), now=NOW
    )
    task = tasks.begin(
        database,
        session_id="routine",
        message_id=message,
        instruction="Chase the renewals",
        trigger="routine",
        toolset="routine",
        owner="test",
        now=NOW,
    )
    card = approvals.create_card(
        database,
        session_id="routine",
        tool_call_id="call-1",
        connection_id=None,
        account="you@acme.com",
        kind="email.send",
        payload={"to": ["priya@acme.com"], "subject": "Renewal", "body": "Hi Priya."},
        summary="Email Priya about the renewal",
        now=NOW,
    )
    action_reviews.bind(database, card.id, task)
    return task


def _ended(database: sqlite3.Connection, task: tasks.Task) -> tuple[str, str | None]:
    found = tasks.find(database, task.id)
    assert found is not None
    return found.status, found.wait_reason


def test_a_question_the_run_asked_is_what_its_task_waits_on_beside_a_waiting_card(
    database: sqlite3.Connection,
) -> None:
    task = _routine_run_with_a_waiting_card(database)

    task_endings.finished(
        database, task, MessageComplete("complete", "Which Priya?"), "answer", now=NOW + 1
    )

    assert _ended(database, task) == ("waiting", "answer")


def test_a_run_that_asked_nothing_waits_on_the_card_it_left(database: sqlite3.Connection) -> None:
    task = _routine_run_with_a_waiting_card(database)

    task_endings.finished(
        database, task, MessageComplete("complete", "Drafted."), None, now=NOW + 1
    )

    assert _ended(database, task) == ("waiting", "approval")


def test_a_failed_run_records_its_error_over_earlier_text(database: sqlite3.Connection) -> None:
    sessions.create_session(database, "chat", source="chat", model="", now=NOW)
    message = sessions.add_message(
        database, "chat", sessions.Message("user", "Check flights"), now=NOW
    )
    task = tasks.begin(
        database,
        session_id="chat",
        message_id=message,
        instruction="Check flights",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )

    task_endings.finished(
        database,
        task,
        MessageComplete("error", "I'll check fares now.", "The model broke."),
        None,
        now=NOW + 1,
    )

    found = tasks.find(database, task.id)
    assert found is not None
    assert found.status == "failed"
    assert found.result == "The model broke."
