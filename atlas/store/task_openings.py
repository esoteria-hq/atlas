"""A hidden wake's message keeps its place as the newest of its chat until its task runs.

A wake Atlas admits in a chat (the user's Hand back after Send it myself, a decided card) stores
its hidden message at once, and its task waits for the turn going there to end before it runs.
That turn's later messages are stored after the wake, and a run reads its history in the order
messages were stored, so the woken run would read its own wake followed by the earlier turn's
answer: the wake looks already answered and Atlas never acts on it. When the task starts, its
wake moves after them (`moved_after_overtaking`). Only a hidden message moves: the desktop never
shows one, so no window holds its id."""

import sqlite3
from dataclasses import replace

from atlas.store.db import transaction
from atlas.store.display_metadata import display_of
from atlas.store.tasks import Task

# Every column that holds a message's id, as (table, column): each with a foreign key to
# `messages(id)`, each INTEGER column named `message_id` (a run call's, which declares none), and
# the one named otherwise (the message a card's outcome was told in).
# `tests/store/test_task_openings.py` holds this to the schema.
POINTING = frozenset(
    {
        ("approvals", "reported_in"),
        ("closing_word_jobs", "message_id"),
        ("compaction_coverage", "message_id"),
        ("compaction_coverage", "summary_id"),
        ("message_files", "message_id"),
        ("message_notes", "message_id"),
        ("model_request_estimates", "message_id"),
        ("sent_messages", "message_id"),
        ("tasks", "message_id"),
        ("trace_calls", "message_id"),
        ("usage", "message_id"),
    }
)


def moved_after_overtaking(database: sqlite3.Connection, task: Task) -> Task:
    """`task` with its hidden opening message stored again as its chat's newest, when another
    task's messages were stored after it while it waited and it has none of its own yet: its run
    then reads the turn that went before it first, and its wake last. Any other task as it is."""
    with transaction(database):
        row = database.execute(
            "SELECT display_metadata,chat_display_metadata FROM messages WHERE id=?",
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
        if row is None or not display_of(*row).hidden or overtaken is None or began is not None:
            return task
        columns = ",".join(
            name for _, name, *_ in database.execute("PRAGMA table_info(messages)") if name != "id"
        )
        # The search indexes follow: the insert and the delete each fire their triggers.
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
