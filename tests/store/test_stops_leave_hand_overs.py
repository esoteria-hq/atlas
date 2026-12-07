"""The user's own Stop leaves a hand-over alone (`keeping_hand_overs`)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import subagent_reports, tasks, waits
from atlas.store.db import connect
from tests.store.work_origins import NOW, asked, subagent


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _waiting(database: sqlite3.Connection, task: tasks.Task, wait: waits.Wait) -> tasks.Task:
    assert tasks.finish(database, task, "waiting", now=NOW, wait_reason=wait)
    found = tasks.find(database, task.id)
    assert found is not None
    return found


def _state(database: sqlite3.Connection, task: tasks.Task) -> tuple[str, str | None, bool]:
    found = tasks.find(database, task.id)
    assert found is not None
    return found.status, found.wait_reason, bool(found.stop_requested)


def test_stopping_the_chat_leaves_its_helper_waiting_on_hand_back(
    database: sqlite3.Connection,
) -> None:
    chat = asked(database, "Sign me in to the supplier portal")
    helper = _waiting(database, subagent(database, chat, "Open the portal"), waits.SIGN_IN)
    busy = subagent(database, chat, "Read the invoices")
    chat = _waiting(database, chat, "children")

    stopped = tasks.stop(database, chat.id, now=NOW + 1, keeping_hand_overs=True)

    assert stopped == [busy.id]
    assert _state(database, helper) == ("waiting", waits.SIGN_IN, False)
    assert _state(database, chat) == ("waiting", "children", False)
    assert _state(database, busy) == ("stopped", None, True)


def test_the_helper_the_users_stop_ended_gives_the_chat_no_report_to_wake_for(
    database: sqlite3.Connection,
) -> None:
    chat = asked(database, "Sign me in to the supplier portal")
    helper = _waiting(database, subagent(database, chat, "Open the portal"), waits.SIGN_IN)
    subagent(database, chat, "Read the invoices")
    chat = _waiting(database, chat, "children")

    tasks.stop(database, chat.id, now=NOW + 1, keeping_hand_overs=True)
    subagent_reports.wake_parents(database, now=NOW + 2)

    assert _state(database, chat) == ("waiting", "children", False)
    assert _state(database, helper) == ("waiting", waits.SIGN_IN, False)


def test_a_running_turn_above_a_hand_over_is_left_to_its_run(
    database: sqlite3.Connection,
) -> None:
    chat = asked(database, "Sign me in to the supplier portal")
    helper = _waiting(database, subagent(database, chat, "Open the portal"), waits.SIGN_IN)

    assert tasks.stop(database, chat.id, now=NOW + 1, keeping_hand_overs=True) == []

    assert _state(database, chat) == ("running", None, False)
    assert _state(database, helper) == ("waiting", waits.SIGN_IN, False)


def test_stopping_a_parent_leaves_its_grandchild_waiting_on_hand_back(
    database: sqlite3.Connection,
) -> None:
    root = asked(database, "Run the Monday routine")
    middle = subagent(database, root, "Check the portal")
    helper = _waiting(database, subagent(database, middle, "Sign in there"), waits.SIGN_IN)
    middle = _waiting(database, middle, "children")

    assert tasks.stop(database, middle.id, now=NOW + 1, keeping_hand_overs=True) == []

    assert _state(database, helper) == ("waiting", waits.SIGN_IN, False)
    assert _state(database, middle) == ("waiting", "children", False)


def test_a_stop_aimed_at_the_helper_itself_ends_it(database: sqlite3.Connection) -> None:
    chat = asked(database, "Sign me in to the supplier portal")
    helper = _waiting(database, subagent(database, chat, "Open the portal"), waits.SIGN_IN)

    assert tasks.stop(database, helper.id, now=NOW + 1, keeping_hand_overs=True) == [helper.id]

    assert _state(database, helper) == ("stopped", None, True)


def test_a_stop_of_atlas_own_ends_the_hand_over_under_it(database: sqlite3.Connection) -> None:
    chat = asked(database, "Sign me in to the supplier portal")
    helper = _waiting(database, subagent(database, chat, "Open the portal"), waits.SIGN_IN)
    chat = _waiting(database, chat, "children")

    stopped = tasks.stop(database, chat.id, now=NOW + 1)

    assert sorted(stopped) == sorted([chat.id, helper.id])
    assert _state(database, helper) == ("stopped", None, True)
