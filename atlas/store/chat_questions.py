"""An optional question belongs to one current chat task and its unchanged user direction."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from atlas.store import tasks, waits
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS


@dataclass(frozen=True)
class Question:
    call_id: str
    arguments: dict[str, Any]


def _direction(database: sqlite3.Connection, task_id: str) -> int:
    row = database.execute(
        "SELECT COALESCE(MAX(id),0) FROM task_authority WHERE task_id=?", (task_id,)
    ).fetchone()
    return row[0]


def save(
    database: sqlite3.Connection, task: tasks.Task, call_id: str, arguments: dict[str, Any]
) -> bool:
    """Replace the optional question only in its still-owned ordinary chat execution; False when
    the execution is no longer this run's, so nothing was asked."""
    with transaction(database):
        if not tasks.owned(database, task):
            return False
        database.execute(
            "INSERT INTO chat_questions(task_id,call_id,direction_id,arguments) VALUES(?,?,?,?) "
            "ON CONFLICT(task_id) DO UPDATE SET call_id=excluded.call_id,"
            "direction_id=excluded.direction_id,arguments=excluded.arguments,answered=0",
            (task.id, call_id, _direction(database, task.id), json.dumps(arguments)),
        )
    return True


def pending(database: sqlite3.Connection, task: tasks.Task) -> Question | None:
    """Ignore answered, stopped, superseded, old-direction and old-task questions. Cheapest checks
    first: a task list asks this of every task, and most are no ordinary chat or have no question
    waiting, which costs one indexed read at most."""
    if task.parent_id is not None or task.trigger != "chat" or task.toolset != "chat":
        return None
    if not database.execute(
        "SELECT 1 FROM chat_questions WHERE task_id=? AND answered=0", (task.id,)
    ).fetchone():
        return None
    current = tasks.find(database, task.id)
    latest = tasks.latest_top_level(database, task.session_id)
    if (
        current is None
        or latest is None
        or latest.id != task.id
        or current.parent_id is not None
        or current.trigger != "chat"
        or current.toolset != "chat"
        or current.stop_requested
        or current.superseded
        or current.status in TASKS.group("not_done")
        or (
            current.wait_reason is not None
            and current.wait_reason not in waits.LEAVES_A_QUESTION_STANDING
        )
    ):
        return None
    row = database.execute(
        "SELECT call_id,arguments FROM chat_questions WHERE task_id=? AND answered=0 "
        "AND direction_id=?",
        (task.id, _direction(database, task.id)),
    ).fetchone()
    return Question(row[0], json.loads(row[1])) if row else None


def consume(database: sqlite3.Connection, task: tasks.Task, call_id: str) -> Question | None:
    """Claim an exact current question once, in the caller's admission transaction: the question
    claimed, or None when it isn't the current one."""
    question = pending(database, task)
    if question is None or question.call_id != call_id:
        return None
    claimed = database.execute(
        "UPDATE chat_questions SET answered=1 WHERE task_id=? AND call_id=? AND answered=0",
        (task.id, call_id),
    ).rowcount
    return question if claimed else None


def reopen_completed(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """After admitting an exact refinement, reopen its completed chat in the same transaction."""
    database.execute(
        "UPDATE tasks SET status='ready',owner=NULL,lease_until=0,"
        "iterations=0,calls_since_direction=0,updated_at=? WHERE id=? AND status='completed' "
        "AND trigger='chat' AND toolset='chat' AND parent_id IS NULL "
        "AND stop_requested=0 AND superseded=0",
        (now, task_id),
    )
