"""Status changes the engine makes to work no run owns, each guarded so it never moves work a run
took up or that already ended."""

import sqlite3

from atlas.store.lifecycles import TASKS
from atlas.store.waits import Wait

_UNFINISHED = TASKS.sql("unfinished")


def done(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Work with nothing to run (the engine's own card, made complete) ends completed, as no run
    finished it: no routine memory, no Open item hears of it."""
    database.execute(
        "UPDATE tasks SET status='completed',wait_reason=NULL,owner=NULL,lease_until=0,"
        f"updated_at=? WHERE id=? AND status IN {_UNFINISHED}",
        (now, task_id),
    )


def wait_on_the_rep(
    database: sqlite3.Connection,
    task_id: str,
    wait: Wait,
    *,
    now: float,
    result: str | None = None,
    only_if_ready: bool = False,
) -> bool:
    """Leave work no run owns waiting on the user for `wait` (its result `result` when given), or,
    with `only_if_ready`, only work that was put back ready, already told; True when it waits.
    Work that completed or was stopped stays as it is; work that failed waits on Try again."""
    sets: dict[str, object] = {"wait_reason": wait, "owner": None, "lease_until": 0}
    if result is not None:
        sets["result"] = result
    if only_if_ready:
        sets["last_notice"] = wait
    return TASKS.move(
        database,
        task_id,
        "waiting",
        sources=("ready",) if only_if_ready else (*TASKS.group("unfinished"), "failed"),
        sets={**sets, "updated_at": now},
    )


def ready_again(database: sqlite3.Connection, task_id: str, wait: Wait, *, now: float) -> None:
    database.execute(
        "UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,updated_at=? "
        "WHERE id=? AND status='waiting' AND wait_reason=?",
        (now, task_id, wait),
    )


def hold_for_access(database: sqlite3.Connection, task_id: str, wait: Wait, *, now: float) -> bool:
    """Hold unfinished event work, with no helpers still going, whose observed connection needs
    reconnecting, waiting for `wait` (`lost_access`); False when that isn't why it can't go on."""
    return bool(
        database.execute(
            "UPDATE tasks SET status='waiting',wait_reason=?,owner=NULL,lease_until=0,"
            "epoch=epoch+1,updated_at=? WHERE id=? AND stop_requested=0 "
            f"AND status IN {_UNFINISHED} "
            "AND EXISTS(SELECT 1 FROM proactive_observations o JOIN connections c "
            "ON c.id=o.connection_id WHERE o.task_id=tasks.id AND c.state='needs_reconnect') "
            "AND NOT EXISTS(SELECT 1 FROM tasks child WHERE child.parent_id=tasks.id "
            f"AND child.status IN {_UNFINISHED})",
            (wait, now, task_id),
        ).rowcount
    )


def complete_blocked(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Work that waited only on its card's fix (`blocked`) is done."""
    database.execute(
        "UPDATE tasks SET status='completed',wait_reason=NULL,updated_at=? WHERE id=? "
        "AND status='waiting' AND wait_reason='blocked'",
        (now, task_id),
    )


def complete_answered(database: sqlite3.Connection, task_id: str, *, now: float) -> bool:
    """End a task waiting on a question's answer (`answer`); True when it moved."""
    return bool(
        database.execute(
            "UPDATE tasks SET status='completed',wait_reason=NULL,updated_at=? WHERE id=? "
            "AND status='waiting' AND wait_reason='answer'",
            (now, task_id),
        ).rowcount
    )


def complete_resolved(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """End a task whose uncertain step the user already answered (`resolved`)."""
    database.execute(
        "UPDATE tasks SET status='completed',updated_at=? WHERE id=? AND status='waiting' "
        "AND wait_reason='resolved'",
        (now, task_id),
    )


def release_to_ready(database: sqlite3.Connection, task_id: str) -> None:
    """Hand a staged or unstarted task off to the ready queue, unowned."""
    database.execute(
        "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task_id,)
    )


def yield_to_waiting(
    database: sqlite3.Connection, task_id: str, owner: str | None, epoch: int
) -> None:
    """Release a running execution to waiting while its retry is due, fenced by owner/epoch."""
    database.execute(
        "UPDATE tasks SET status='waiting',owner=NULL,lease_until=0 "
        "WHERE id=? AND owner=? AND epoch=? AND stop_requested=0",
        (task_id, owner, epoch),
    )


def stop_going(database: sqlite3.Connection) -> None:
    """Mark every ready or running task stopped in a copied profile snapshot."""
    database.execute(
        "UPDATE tasks SET status='stopped',owner=NULL,lease_until=0 "
        f"WHERE status IN {TASKS.sql('going')}"
    )
