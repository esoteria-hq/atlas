"""Pure-plumbing performance and behavioral-equivalence tests for step history, trace batching,
and rerun state recording."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.store import tasks
from atlas.store.db import connect, transaction
from atlas.store.sessions import (
    Message,
    StoredNote,
    active_history,
    add_message,
    add_note,
    create_session,
    model_task_context,
)


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as conn:
        yield conn


def _traced_sql(conn: sqlite3.Connection) -> list[str]:
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    return statements


def test_active_history_cache_hits_and_invalidates_across_writes_and_connections(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "s1", source="chat", model="gpt-6-luna", now=1.0)
    first_id = add_message(database, "s1", Message("user", "hello"), now=1.0)
    add_note(database, first_id, StoredNote(trusted="note-1"), now=1.0)
    add_message(database, "s1", Message("assistant", "world"), now=2.0)

    baseline = active_history(database, "s1")
    assert len(baseline) == 2

    sql = _traced_sql(database)
    try:
        for _ in range(20):
            again = active_history(database, "s1")
            assert again == baseline
            again.append(again[0])
    finally:
        database.set_trace_callback(None)

    message_queries = [s for s in sql if "FROM messages" in s or "FROM message_notes" in s]
    assert message_queries == [], f"expected zero message/note queries on cache hits, got {sql}"
    assert len(active_history(database, "s1")) == 2

    add_message(database, "s1", Message("user", "same-conn update"), now=3.0)
    after_same_conn = active_history(database, "s1")
    assert len(after_same_conn) == 3
    assert after_same_conn[-1].message.content == "same-conn update"

    with closing(connect()) as other:
        add_message(other, "s1", Message("assistant", "other-conn update"), now=4.0)
    after_other_conn = active_history(database, "s1")
    assert len(after_other_conn) == 4
    assert after_other_conn[-1].message.content == "other-conn update"


def test_active_history_never_caches_uncommitted_rolled_back_writes(
    database: sqlite3.Connection,
) -> None:
    create_session(database, "s-tx", source="chat", model="gpt-6-luna", now=1.0)
    add_message(database, "s-tx", Message("user", "committed"), now=1.0)
    assert len(active_history(database, "s-tx")) == 1

    with pytest.raises(RuntimeError, match="rollback"), transaction(database):
        database.execute(
            "INSERT INTO messages (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            ("s-tx", "user", "uncommitted", 2.0),
        )
        during_tx = active_history(database, "s-tx")
        assert len(during_tx) == 2
        raise RuntimeError("rollback")

    after_rollback = active_history(database, "s-tx")
    assert [m.message.content for m in after_rollback] == ["committed"]


def test_active_history_cache_separates_task_contexts(database: sqlite3.Connection) -> None:
    create_session(database, "s-task", source="chat", model="gpt-6-luna", now=1.0)
    m1 = add_message(database, "s-task", Message("user", "first"), now=1.0)
    t1 = tasks.begin(
        database,
        session_id="s-task",
        message_id=m1,
        instruction="first",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=1.0,
    )
    add_message(database, "s-task", Message("assistant", "t1 reply"), now=1.5, task_id=t1.id)
    m2 = add_message(database, "s-task", Message("user", "second"), now=2.0)
    t2 = tasks.begin(
        database,
        session_id="s-task",
        message_id=m2,
        instruction="second",
        trigger="chat",
        toolset="chat",
        owner="test",
        now=2.0,
    )
    add_message(database, "s-task", Message("assistant", "t2 reply"), now=2.5, task_id=t2.id)

    token = model_task_context.set(t1.id)
    try:
        t1_history = [m.message.content for m in active_history(database, "s-task")]
    finally:
        model_task_context.reset(token)

    token = model_task_context.set(t2.id)
    try:
        t2_history = [m.message.content for m in active_history(database, "s-task")]
    finally:
        model_task_context.reset(token)

    assert "t1 reply" in t1_history and "t2 reply" not in t1_history
    assert "t2 reply" in t2_history and "t1 reply" not in t2_history
