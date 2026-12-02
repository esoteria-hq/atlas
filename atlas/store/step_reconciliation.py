"""Reconciling a task's steps that may have had an effect nobody confirmed (started and never
answered, or answered uncertain): which they are, and settling each with the evidence the user
or Atlas gave, in place of the model's unanswered result. The steps themselves are `tasks`'."""

import json
import sqlite3
from typing import Literal

from atlas.store import tasks
from atlas.store.db import transaction
from atlas.tool_names import old_names


def pending_steps(database: sqlite3.Connection, task_id: str) -> list[tuple[str, str]]:
    return [
        tuple(row)
        for row in database.execute(
            (
                "SELECT call_id,name FROM task_steps WHERE task_id=? AND status IN"
                " ('started','uncertain')"
            ),
            (task_id,),
        )
    ]


# The one step safe to run again when a run was cut short in it: checking on Subagents. Not a
# cut-off `Task`: the next run's model would call it again under a new call id, which its
# delegation key doesn't match, so reconciliation answers it with the Subagent it started. A step
# stored before the tool was renamed has an old name.
_REPEATABLE_STEPS = ("CheckSubagent", *old_names("CheckSubagent"))


def has_uncertain_steps(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether a step of `task_id` may have had an effect nobody has confirmed: one started and
    never answered, or answered uncertain, other than one of `_REPEATABLE_STEPS`."""
    return (
        database.execute(
            (
                "SELECT 1 FROM task_steps WHERE task_id=? AND status IN "
                "('started','uncertain') AND name NOT IN "
                f"({', '.join('?' for _ in _REPEATABLE_STEPS)}) LIMIT 1"
            ),
            (task_id, *_REPEATABLE_STEPS),
        ).fetchone()
        is not None
    )


def resolve_step(
    database: sqlite3.Connection,
    task_id: str,
    call_id: str,
    outcome: str,
    receipt: str,
    *,
    now: float,
    by: Literal["rep", "atlas"] = "rep",
) -> bool:
    """Save the evidence (the user's, or what Atlas itself saw when it looked) and replace only
    the model's unanswered/unknown tool result."""
    if not receipt.strip():
        return False
    with transaction(database):
        task = tasks.find(database, task_id)
        if task is None or task.status != "waiting" or task.wait_reason != "reconciliation":
            return False
        step = database.execute(
            (
                "SELECT name,output FROM task_steps WHERE task_id=? AND call_id=? "
                "AND status!='completed'"
            ),
            (task_id, call_id),
        ).fetchone()
        if step is None:
            return False
        database.execute(
            "INSERT INTO task_step_receipts VALUES (?,?,?,?,?,?)",
            (task_id, call_id, outcome, receipt, step[1], now),
        )
        result = {"message" if outcome == "completed" else "error": receipt, "recorded_by": by}
        output = json.dumps(result)
        database.execute(
            "UPDATE task_steps SET status='completed',output=? WHERE task_id=? AND call_id=?",
            (output, task_id, call_id),
        )
        metadata = json.dumps({"ok": outcome == "completed", "summary": receipt[:200]})
        changed = database.execute(
            "UPDATE messages SET content=?,api_content=NULL,display_metadata=? "
            "WHERE session_id=? AND role='tool' AND tool_call_id=?",
            (output, metadata, task.session_id, call_id),
        ).rowcount
        if not changed:
            from atlas.store.sessions import DisplayMetadata, Message, add_message

            add_message(
                database,
                task.session_id,
                Message(
                    "tool",
                    output,
                    tool_call_id=call_id,
                    tool_name=step[0],
                    display_metadata=DisplayMetadata(
                        ok=outcome == "completed", summary=receipt[:200]
                    ),
                ),
                now=now,
            )
        if not has_uncertain_steps(database, task_id):
            database.execute(
                "UPDATE tasks SET wait_reason='resolved',updated_at=? WHERE id=?", (now, task_id)
            )
    return True
