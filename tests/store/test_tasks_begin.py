"""`tasks.begin` inserts the task and links its message in a single transaction."""

import sqlite3
from contextlib import closing

import pytest

from atlas.store import tasks
from atlas.store.db import connect
from atlas.store.sessions import Message, add_message, create_session


def test_begin_rolls_back_task_insert_when_linking_message_fails() -> None:
    with closing(connect()) as database:
        create_session(database, "s-atomic", source="chat", model="gpt-6-luna", now=1.0)
        message_id = add_message(
            database, "s-atomic", Message(role="user", content="hello"), now=1.0
        )
        database.execute(
            "CREATE TRIGGER fail_message_link BEFORE UPDATE ON messages "
            "BEGIN SELECT RAISE(ABORT, 'simulated link failure'); END"
        )

        with pytest.raises(sqlite3.IntegrityError, match="simulated link failure"):
            tasks.begin(
                database,
                session_id="s-atomic",
                message_id=message_id,
                instruction="hello",
                trigger="chat",
                toolset="chat",
                owner="worker-1",
                now=2.0,
            )

        count = database.execute("SELECT count(*) FROM tasks").fetchone()[0]
        assert count == 0

        database.execute("DROP TRIGGER fail_message_link")
        created = tasks.begin(
            database,
            session_id="s-atomic",
            message_id=message_id,
            instruction="hello",
            trigger="chat",
            toolset="chat",
            owner="worker-1",
            now=3.0,
        )
        linked = database.execute(
            "SELECT task_id FROM messages WHERE id = ?", (message_id,)
        ).fetchone()[0]
        assert linked == created.id
