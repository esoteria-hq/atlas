"""The Task call that started a Subagent, from its delegation key: its parent's task id and the
call's id (`harness.delegation.Delegations._start`)."""

import sqlite3

from atlas.store import tasks


def started_in(database: sqlite3.Connection, task: tasks.Task, session_id: str) -> str | None:
    """The tool call of a run in `session_id` that started `task`, or the Subagent it works under.
    None for a task of that session, or one no call there started."""
    while task.parent_id and task.session_id != session_id:
        parent = tasks.find(database, task.parent_id)
        if parent is None:
            return None
        if parent.session_id == session_id:
            row = database.execute(
                "SELECT delegation_key FROM tasks WHERE id=?", (task.id,)
            ).fetchone()
            key: str | None = row[0] if row else None
            prefix = parent.id + ":"
            return key.removeprefix(prefix) if key and key.startswith(prefix) else None
        task = parent
    return None
