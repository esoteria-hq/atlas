"""Queue Subagents and claim their finished reports once, incrementally for chat families."""

import sqlite3

from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

_FINISHED = TASKS.sql("finished")
_STUCK_CHILD = "('stalled','iterations','context','check-in')"


def _settled(alias: str) -> str:
    return (
        f"({alias}.status IN {_FINISHED} "
        f"OR ({alias}.status='waiting' AND {alias}.wait_reason IN {_STUCK_CHILD}))"
    )


_CHAT_PARENT = (
    "EXISTS (WITH RECURSIVE ancestors(id,parent_id,trigger,toolset) AS ("
    "SELECT id,parent_id,trigger,toolset FROM tasks WHERE id=child.parent_id UNION "
    "SELECT t.id,t.parent_id,t.trigger,t.toolset FROM tasks t JOIN ancestors a "
    "ON t.id=a.parent_id) SELECT 1 FROM ancestors WHERE parent_id IS NULL "
    "AND trigger='chat' AND toolset='chat')"
)
_REPORT_READY = (
    f"{_settled('child')} AND ({_CHAT_PARENT} OR NOT EXISTS (SELECT 1 FROM tasks sibling "
    "WHERE sibling.parent_id=child.parent_id AND sibling.batch IS child.batch "
    f"AND NOT {_settled('sibling')}))"
)


def wake_parents(database: sqlite3.Connection, *, now: float) -> None:
    """Deliver finished chat Subagents without waiting for siblings; other surfaces keep batches.

    Claim all currently ready reports atomically, once across restarts. A running parent is
    never interrupted or queued twice, and unfinished siblings remain unreported.
    """
    if not parents_to_wake(database):
        return
    with transaction(database):
        for parent_id in parents_to_wake(database):
            database.execute(
                "UPDATE tasks SET status='ready',wait_reason=NULL,reporting=1,updated_at=? "
                "WHERE id=?",
                (now, parent_id),
            )
            database.execute(
                f"UPDATE tasks SET reported=1 WHERE id IN (SELECT child.id FROM tasks child "
                f"WHERE child.parent_id=? AND {_REPORT_READY})",
                (parent_id,),
            )


def parents_to_wake(database: sqlite3.Connection) -> list[str]:
    """The tasks waiting on their Subagents that the next `wake_parents` wakes: a report to give
    (a chat's finished Subagent, or a whole finished batch), or no Subagent still going."""
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM tasks WHERE status='waiting' AND wait_reason='children' "
            "AND stop_requested=0 AND (EXISTS (SELECT 1 FROM tasks child "
            "WHERE child.parent_id=tasks.id AND child.reported=0 AND child.superseded=0 "
            f"AND {_REPORT_READY}) OR NOT EXISTS (SELECT 1 FROM tasks child "
            f"WHERE child.parent_id=tasks.id AND NOT {_settled('child')}))"
        )
    ]


def reporting(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether this task was woken to tell the user about a finished Subagent batch."""
    row = database.execute("SELECT reporting FROM tasks WHERE id=?", (task_id,)).fetchone()
    return bool(row and row[0])


def reported_batch(database: sqlite3.Connection, task_id: str) -> None:
    with transaction(database):
        database.execute("UPDATE tasks SET reporting=0 WHERE id=?", (task_id,))


def mark_reported(database: sqlite3.Connection, task_ids: list[str]) -> None:
    with transaction(database):
        database.executemany(
            "UPDATE tasks SET reported=1, parent_told=status||':'||COALESCE(wait_reason,'') "
            "WHERE id=?",
            [(task_id,) for task_id in task_ids],
        )


def reported_subagents(database: sqlite3.Connection, task_id: str) -> set[str]:
    """The Subagents of this task whose results the parent has been woken to report."""
    rows = database.execute("SELECT id FROM tasks WHERE parent_id=? AND reported=1", (task_id,))
    return {row[0] for row in rows}


def unreported_subagents(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether a Subagent of this task is still working or finished without being reported."""
    return bool(
        database.execute(
            "SELECT 1 FROM tasks WHERE parent_id=? AND superseded=0 "
            f"AND (reported=0 OR NOT {_settled('tasks')})",
            (task_id,),
        ).fetchone()
    )


def queue_subagent(database: sqlite3.Connection, task_id: str, *, batch: int) -> None:
    """Make a newly assigned Subagent ready to run as part of its parent's batch: the parent
    execution's epoch."""
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0,batch=? WHERE id=?",
            (batch, task_id),
        )
