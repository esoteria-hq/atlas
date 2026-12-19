"""A Subagent that stalls into waiting/stalled wakes its waiting parent instead of deadlocking."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.harness import task_endings
from atlas.harness.events import MessageComplete
from atlas.store import sessions, subagent_reports, tasks, waits
from atlas.store.db import connect

NOW = 1_800_000_000.0


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _chat_parent_with_child(database: sqlite3.Connection) -> tuple[tasks.Task, tasks.Task]:
    sessions.create_session(database, "chat", source="chat", model="", now=NOW)
    sessions.create_session(database, "child-session", source="job", model="", now=NOW)
    parent_msg = sessions.add_message(
        database, "chat", sessions.Message("user", "Check invoices"), now=NOW
    )
    parent = tasks.begin(
        database,
        session_id="chat",
        message_id=parent_msg,
        instruction="Check invoices",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )
    child_msg = sessions.add_message(
        database, "child-session", sessions.Message("user", "Search invoices"), now=NOW
    )
    child = tasks.begin(
        database,
        session_id="child-session",
        message_id=child_msg,
        instruction="Search invoices",
        trigger="job",
        toolset="child",
        owner="test",
        now=NOW,
        parent_id=parent.id,
        subagent_type="executor",
    )
    tasks.finish(database, parent, "waiting", now=NOW, wait_reason="children")
    return parent, child


@pytest.mark.parametrize("reason", ["stalled", "iterations", "context", "check-in"])
def test_a_stuck_subagent_keeps_its_wait_and_wakes_its_waiting_parent(
    database: sqlite3.Connection, reason: waits.Wait
) -> None:
    parent, child = _chat_parent_with_child(database)
    notice = "Atlas kept repeating SearchFiles without progress, so it paused."
    if reason == "stalled":
        tasks.stall(database, child, notice)
    else:
        tasks.pause(database, child, reason)
    task_endings.finished(
        database,
        child,
        MessageComplete("complete", notice, stalled=reason == "stalled"),
        None,
        now=NOW + 1,
    )

    ended_child = tasks.find(database, child.id)
    assert ended_child is not None
    assert (ended_child.status, ended_child.wait_reason) == ("waiting", reason)

    assert subagent_reports.parents_to_wake(database) == [parent.id]
    subagent_reports.wake_parents(database, now=NOW + 2)

    woken_parent = tasks.find(database, parent.id)
    assert woken_parent is not None
    assert (woken_parent.status, woken_parent.wait_reason) == ("ready", None)
    assert subagent_reports.reporting(database, parent.id) is True
    assert subagent_reports.reported_subagents(database, parent.id) == {child.id}
    assert subagent_reports.unreported_subagents(database, parent.id) is False


def test_a_subagent_waiting_on_sign_in_does_not_wake_its_parent_early(
    database: sqlite3.Connection,
) -> None:
    parent, child = _chat_parent_with_child(database)
    tasks.finish(database, child, "waiting", now=NOW + 1, wait_reason="sign-in")

    assert subagent_reports.parents_to_wake(database) == []
    assert subagent_reports.unreported_subagents(database, parent.id) is True
