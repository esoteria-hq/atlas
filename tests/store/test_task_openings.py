"""A hidden wake that another turn's answer overtook moves after it as its task starts, with
everything that names it by id; the search indexes follow it."""

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import task_openings, tasks
from atlas.store.db import connect
from atlas.store.sessions import DisplayMetadata, Message, add_message, create_session

NOW = 1_800_000_000.0
WAKE = "The user handed the screen back after choosing to send it themselves"


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def test_every_column_holding_a_message_id_moves_with_it(database: sqlite3.Connection) -> None:
    """A table added later that names a message by id moves with the wake too, so the wake's old
    row never leaves an id pointing nowhere (or a foreign key refusing its delete)."""
    found: set[tuple[str, str]] = set()
    tables = [
        row[0]
        for row in database.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT LIKE '%!_fts%' ESCAPE '!'"
        )
    ]
    for table in tables:
        pointing = {
            fk[3]
            for fk in database.execute(f'PRAGMA foreign_key_list("{table}")')
            if fk[2] == "messages"
        }
        for column in database.execute(f'PRAGMA table_info("{table}")'):
            name, kind = column[1], (column[2] or "").upper()
            if name in pointing or (name.endswith("message_id") and "INT" in kind):
                found.add((table, name))

    # A card's outcome names the message it was told in under a name of its own.
    assert found | {("approvals", "reported_in")} == task_openings.POINTING


def _chat(database: sqlite3.Connection, *, hidden: bool = True) -> tuple[tasks.Task, int]:
    """A chat whose turn answered after a wake was admitted: the wake's task, and the answer."""
    session_id = uuid.uuid4().hex
    create_session(database, session_id, source="chat", model="gpt-6-luna", now=NOW)
    asked = add_message(database, session_id, Message("user", "Remove Rosa"), now=NOW)
    turn = _task(database, session_id, asked)
    shown = DisplayMetadata(from_atlas=True, hidden=hidden)
    woke = add_message(database, session_id, Message("user", WAKE, display_metadata=shown), now=NOW)
    wake = _task(database, session_id, woke)
    answer = add_message(
        database, session_id, Message("assistant", "Rosa's is yours"), now=NOW, task_id=turn.id
    )
    return wake, answer


def _task(database: sqlite3.Connection, session_id: str, message_id: int) -> tasks.Task:
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=NOW,
    )


def test_an_overtaken_wake_moves_after_the_answer_with_its_task_and_search(
    database: sqlite3.Connection,
) -> None:
    wake, answer = _chat(database)

    moved = task_openings.moved_after_overtaking(database, wake)

    assert moved.message_id > answer
    assert tasks.find(database, wake.id) == moved
    assert database.execute(
        "SELECT content, task_id FROM messages WHERE id=?", (moved.message_id,)
    ).fetchone() == (WAKE, wake.id)
    assert (
        database.execute("SELECT 1 FROM messages WHERE id=?", (wake.message_id,)).fetchone() is None
    )
    found = {
        row[0]
        for row in database.execute(
            "SELECT rowid FROM messages_fts WHERE messages_fts MATCH 'handed'"
        )
    }
    assert found == {moved.message_id}
    chat_indexed = {row[0] for row in database.execute("SELECT rowid FROM chat_messages_fts")}
    assert wake.message_id not in chat_indexed


@pytest.mark.parametrize("why", ["shown to the user", "already began"])
def test_an_opening_the_desktop_may_hold_or_a_run_began_after_stays(
    why: str, database: sqlite3.Connection
) -> None:
    wake, _ = _chat(database, hidden=why != "shown to the user")
    if why == "already began":
        add_message(
            database, wake.session_id, Message("assistant", "Checking"), now=NOW, task_id=wake.id
        )

    assert task_openings.moved_after_overtaking(database, wake) == wake
