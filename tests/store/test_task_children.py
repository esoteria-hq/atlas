"""Chat root lookup and active direct children queries for tasks."""

import sqlite3
from contextlib import closing

from atlas.store import sessions, tasks
from atlas.store.db import connect


def _begin(
    database: sqlite3.Connection,
    *,
    session_id: str,
    trigger: str,
    parent_id: str | None = None,
    now: float = 10.0,
) -> tasks.Task:
    sessions.create_session(database, session_id, source="chat", model="deepseek-flash", now=now)
    message_id = sessions.add_message(
        database, session_id, sessions.Message("user", "hello"), now=now
    )
    return tasks.begin(
        database,
        session_id=session_id,
        message_id=message_id,
        instruction="work",
        trigger=trigger,
        toolset="chat",
        owner="engine-1",
        now=now,
        parent_id=parent_id,
    )


def test_chat_root_walks_parent_chain_for_chat_trees_only() -> None:
    with closing(connect()) as database:
        chat = _begin(database, session_id="chat-root", trigger="chat", now=1.0)
        child = _begin(database, session_id="chat-child", trigger="job", parent_id=chat.id, now=2.0)
        grandchild = _begin(
            database, session_id="chat-grand", trigger="job", parent_id=child.id, now=3.0
        )
        routine = _begin(database, session_id="routine-root", trigger="job", now=4.0)
        routine_child = _begin(
            database, session_id="routine-child", trigger="job", parent_id=routine.id, now=5.0
        )
        compose = _begin(database, session_id="compose-root", trigger="compose", now=6.0)

        assert tasks.chat_root(database, chat) == chat
        assert tasks.chat_root(database, child) == chat
        assert tasks.chat_root(database, grandchild) == chat
        assert tasks.chat_root(database, routine) is None
        assert tasks.chat_root(database, routine_child) is None
        assert tasks.chat_root(database, compose) is None


def test_active_children_returns_unfinished_non_superseded_direct_children_in_order() -> None:
    with closing(connect()) as database:
        parent = _begin(database, session_id="parent", trigger="chat", now=1.0)
        running = _begin(database, session_id="c-run", trigger="job", parent_id=parent.id, now=2.0)
        waiting = _begin(database, session_id="c-wait", trigger="job", parent_id=parent.id, now=3.0)
        ready = _begin(database, session_id="c-ready", trigger="job", parent_id=parent.id, now=4.0)
        done = _begin(database, session_id="c-done", trigger="job", parent_id=parent.id, now=5.0)
        failed = _begin(database, session_id="c-fail", trigger="job", parent_id=parent.id, now=6.0)
        stopped = _begin(database, session_id="c-stop", trigger="job", parent_id=parent.id, now=7.0)
        superseded = _begin(
            database, session_id="c-sup", trigger="job", parent_id=parent.id, now=8.0
        )
        _begin(database, session_id="grand", trigger="job", parent_id=running.id, now=9.0)

        database.execute("UPDATE tasks SET status='waiting' WHERE id=?", (waiting.id,))
        database.execute("UPDATE tasks SET status='ready' WHERE id=?", (ready.id,))
        database.execute("UPDATE tasks SET status='completed' WHERE id=?", (done.id,))
        database.execute("UPDATE tasks SET status='failed' WHERE id=?", (failed.id,))
        database.execute("UPDATE tasks SET status='stopped' WHERE id=?", (stopped.id,))
        database.execute("UPDATE tasks SET superseded=1 WHERE id=?", (superseded.id,))

        active = tasks.active_children(database, parent.id)

        assert [child.id for child in active] == [running.id, waiting.id, ready.id]
