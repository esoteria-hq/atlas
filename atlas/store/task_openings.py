"""A hidden wake's or queued incoming handoff's message keeps its place as the newest of its chat
until its task runs."""

import sqlite3
from dataclasses import replace

from atlas.store.db import transaction
from atlas.store.display_metadata import display_of
from atlas.store.tasks import Task

POINTING = frozenset(
    {
        ("approvals", "reported_in"),
        ("ai_answers", "after_message_id"),
        ("closing_word_jobs", "message_id"),
        ("compaction_coverage", "message_id"),
        ("compaction_coverage", "summary_id"),
        ("message_embeddings", "message_id"),
        ("message_files", "message_id"),
        ("message_notes", "message_id"),
        ("model_request_estimates", "message_id"),
        ("primary_deliveries", "message_id"),
        ("sent_messages", "message_id"),
        ("tasks", "message_id"),
        ("trace_calls", "message_id"),
        ("usage", "message_id"),
    }
)


def moved_after_overtaking(database: sqlite3.Connection, task: Task) -> Task:
    """`task` with its hidden wake or queued handoff opening stored again as its chat's newest,
    when another task's messages were stored after it while it waited and it has none of its own
    yet; any other task as it is."""
    with transaction(database):
        row = database.execute(
            "SELECT display_metadata,chat_display_metadata,handoff_json FROM messages WHERE id=?",
            (task.message_id,),
        ).fetchone()
        overtaken = database.execute(
            "SELECT 1 FROM messages WHERE session_id=? AND id>? AND task_id IS NOT NULL "
            "AND task_id<>? LIMIT 1",
            (task.session_id, task.message_id, task.id),
        ).fetchone()
        began = database.execute(
            "SELECT 1 FROM messages WHERE task_id=? AND id<>? LIMIT 1", (task.id, task.message_id)
        ).fetchone()
        movable = row is not None and (display_of(row[0], row[1]).hidden or row[2] is not None)
        if not movable or overtaken is None or began is not None:
            return task
        columns = ",".join(
            name for _, name, *_ in database.execute("PRAGMA table_info(messages)") if name != "id"
        )
        moved = database.execute(
            f"INSERT INTO messages ({columns}) SELECT {columns} FROM messages WHERE id=?",
            (task.message_id,),
        ).lastrowid
        assert moved is not None
        for table, column in sorted(POINTING):
            database.execute(
                f"UPDATE {table} SET {column}=? WHERE {column}=?", (moved, task.message_id)
            )
        database.execute("DELETE FROM messages WHERE id=?", (task.message_id,))
    return replace(task, message_id=moved)
