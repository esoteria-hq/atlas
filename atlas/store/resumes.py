"""Atlas picking its own work up again after it lost its place (a checkpoint it couldn't save),
which is never the user's to fix."""

import sqlite3
from typing import Any

from atlas.store import next_checks, notifications, sessions, stuck_cards, tasks
from atlas.store.db import transaction

LOST_PLACE = "checkpoint"
TRIES = 3
# Seconds before the first try; each later one waits four times as long.
FIRST_WAIT = 60.0
STALE_AFTER = 86400.0
GAVE_UP = "Atlas lost its place on this and couldn't pick it up again. Ask again to start over."


def resume_due(database: sqlite3.Connection, now: float) -> None:
    """Resume the work that lost its place once its wait is over, or let it go after its tries. A
    task's tries count across its life; the user's Continue starts them afresh."""
    for task_id, paused_at, attempts, next_at in _lost_place(database):
        if attempts is None and now - paused_at >= STALE_AFTER:
            _let_go(database, task_id, now)
        elif attempts is None:
            with transaction(database):
                _plan(database, task_id, 0, now + FIRST_WAIT)
        elif now < next_at:
            continue
        elif attempts < TRIES:
            _resume(database, task_id, attempts + 1, now)
        else:
            _let_go(database, task_id, now)


def due(database: sqlite3.Connection, now: float) -> list[str]:
    """The work the next `resume_due` resumes: its wait over by `now`, with tries left."""
    return [
        task_id
        for task_id, _, attempts, next_at in _lost_place(database)
        if attempts is not None and next_at <= now and attempts < TRIES
    ]


def _lost_place(database: sqlite3.Connection) -> list[tuple[Any, ...]]:
    return database.execute(
        "SELECT t.id,t.updated_at,r.attempts,r.next_at FROM tasks t "
        "LEFT JOIN task_resumes r ON r.task_id=t.id "
        "WHERE t.status='waiting' AND t.wait_reason=? AND t.stop_requested=0 AND t.superseded=0",
        (LOST_PLACE,),
    ).fetchall()


def _plan(database: sqlite3.Connection, task_id: str, attempts: int, next_at: float) -> None:
    """In the caller's transaction: outside one, Python's sqlite3 opens one it never closes."""
    database.execute(
        "INSERT INTO task_resumes VALUES(?,?,?) ON CONFLICT(task_id) "
        "DO UPDATE SET attempts=excluded.attempts,next_at=excluded.next_at",
        (task_id, attempts, next_at),
    )


def _resume(database: sqlite3.Connection, task_id: str, attempts: int, now: float) -> None:
    with transaction(database):
        database.execute("DELETE FROM task_checkpoint_attempts WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM compaction_attempts WHERE task_id=?", (task_id,))
        database.execute(
            "UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,"
            "updated_at=?,queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks) "
            "WHERE id=? AND status='waiting' AND wait_reason=?",
            (now, task_id, LOST_PLACE),
        )
        stuck_cards.clear(database, [task_id])
        _plan(database, task_id, attempts, now + FIRST_WAIT * 4**attempts)


def _let_go(database: sqlite3.Connection, task_id: str, now: float) -> None:
    task = tasks.find(database, task_id)
    assert task is not None
    root = tasks.root(database, task)
    with transaction(database):
        if _atlas_own(database, root):
            stopped = tasks.stop(database, task_id, now=now, cancel_routines=False)
            notifications.settle(database, stopped)
            stuck_cards.clear(database, stopped)
            for each in stopped:
                next_checks.failed(database, each, now)
        else:
            tasks.fail(database, task_id, GAVE_UP, now=now)
            if root.trigger in {"chat", "compose"}:
                message = sessions.Message("assistant", GAVE_UP)
                sessions.add_message(database, root.session_id, message, now=now)
        database.execute("DELETE FROM task_resumes WHERE task_id=?", (task_id,))


def _atlas_own(database: sqlite3.Connection, root: tasks.Task) -> bool:
    if root.trigger == "round":
        return True
    wake_up = database.execute(
        "SELECT 1 FROM execution_cards WHERE task_id=? AND routine_id IS NULL", (root.id,)
    ).fetchone()
    check = database.execute(
        "SELECT 1 FROM routine_runs r JOIN open_item_checks c ON c.routine_id=r.routine_id "
        "WHERE r.task_id=?",
        (root.id,),
    ).fetchone()
    return root.trigger == "event" and wake_up is not None or check is not None
