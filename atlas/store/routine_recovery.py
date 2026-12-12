"""Durable bounded routine read retries, deadline escalation and expiry."""

import hashlib
import sqlite3

from atlas.store import execution_cards, routine_automation, routine_states, routines, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS

_DEADLINE_PASSED = "Its routine's deadline passed."

RETRY_DELAYS: tuple[float, ...] = (15.0, 60.0, 180.0)
MOST_RETRIES = len(RETRY_DELAYS)
_JITTER_FRACTION = 0.15


def retry_delay(task_id: str, attempt: int) -> float:
    """Jittered backoff delay for `attempt` (1-indexed), deterministic per `(task_id, attempt)` so
    many routines waking together spread out instead of spiking the host at once."""
    base = RETRY_DELAYS[min(max(attempt, 1), MOST_RETRIES) - 1]
    digest = hashlib.blake2b(f"{task_id}:{attempt}".encode(), digest_size=4).digest()
    unit = int.from_bytes(digest, "big") / 0xFFFFFFFF  # 0.0 .. 1.0
    factor = (1.0 - _JITTER_FRACTION) + (2.0 * _JITTER_FRACTION * unit)
    return round(base * factor, 3)


def retries_used(database: sqlite3.Connection, task_id: str) -> int:
    row = database.execute(
        "SELECT attempts FROM routine_retries WHERE task_id=?", (task_id,)
    ).fetchone()
    return int(row[0]) if row else 0


def defer(database: sqlite3.Connection, task: tasks.Task, reason: str, now: float) -> bool:
    """Stage a quiet retry while the executor owns the task; finish preserves the private wait.
    False, staging nothing, when retrying can't help any more: the run used its `MOST_RETRIES`,
    the next try would come after the routine's end date, or the goal is no longer active."""
    card = execution_cards.find(database, task.id)
    if card is None or not tasks.owned(database, task, now=now):
        return False
    if database.execute(
        "SELECT 1 FROM task_steps WHERE task_id=? AND status='started'",
        (task.id,),
    ).fetchone():
        return False
    with transaction(database):
        previous = database.execute(
            "SELECT attempts FROM routine_retries WHERE task_id=?", (task.id,)
        ).fetchone()
        attempt = (previous[0] if previous else 0) + 1
        moment = now + retry_delay(task.id, attempt)
        automation = routine_automation.find(database, card.routine_id) if card.routine_id else None
        routine = routines.find(database, card.routine_id) if card.routine_id else None
        deadlines = [routine.ends_at if routine else None, card.deliver_at]
        deadline = min((at for at in deadlines if at is not None), default=None)
        if (
            attempt > MOST_RETRIES
            or deadline is not None
            and moment >= deadline
            or automation
            and automation.state != "active"
        ):
            return False
        database.execute(
            "INSERT INTO routine_retries VALUES(?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET "
            "attempts=excluded.attempts,next_at=excluded.next_at,reason=excluded.reason",
            (task.id, attempt, moment, reason[:2000]),
        )
        database.execute("UPDATE tasks SET wait_reason='routine-retry' WHERE id=?", (task.id,))
    return True


_RETRY_DUE = (
    "status='waiting' AND wait_reason='routine-retry' AND stop_requested=0 "
    "AND id IN (SELECT task_id FROM routine_retries WHERE next_at<=?)"
)


def wake(database: sqlite3.Connection, now: float) -> None:
    if (
        database.execute(f"SELECT 1 FROM tasks WHERE {_RETRY_DUE} LIMIT 1", (now,)).fetchone()
        is None
    ):
        return
    with transaction(database):
        database.execute(
            f"UPDATE tasks SET status='ready',wait_reason=NULL,updated_at=? WHERE {_RETRY_DUE}",
            (now, now),
        )


def retries_due(database: sqlite3.Connection, now: float) -> list[str]:
    """The runs whose quiet retry is due by `now`: the next `wake` wakes them."""
    return [row[0] for row in database.execute(f"SELECT id FROM tasks WHERE {_RETRY_DUE}", (now,))]


def _fence_then_fail(
    database: sqlite3.Connection, routine_id: str, runs: list[str], now: float
) -> None:
    routine_states.fence(database, routine_id, "stopped")
    for run in runs:
        tasks.queue_revocation(database, run)
        tasks.fail(database, run, _DEADLINE_PASSED, now=now)


def expire(database: sqlite3.Connection, now: float) -> None:
    """End routines whose end date has come, as their goal's deadline: unfinished occurrences
    deliver a meaningful deadline failure, and a stuck card of the routine ends so too
    (`stuck_cards.ended`)."""
    rows = database.execute(
        "SELECT r.id FROM routines r LEFT JOIN routine_automation a ON a.routine_id=r.id "
        "WHERE r.ends_at<=? AND r.deleted=0 AND (a.state='active' OR a.state IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM routine_controls c WHERE c.routine_id=r.id "
        "AND c.state='stopped'))",
        (now,),
    ).fetchall()
    if not rows:
        return
    with transaction(database):
        for row in rows:
            active = database.execute(
                "SELECT t.id FROM tasks t JOIN routine_runs r ON r.task_id=t.id "
                "WHERE r.routine_id=? "
                f"AND t.status IN {TASKS.sql('unfinished')}",
                (row[0],),
            ).fetchall()
            _fence_then_fail(database, row[0], [item[0] for item in active], now)
            routine_automation.stop_tree(database, row[0], now, why=_DEADLINE_PASSED)
            routine_states.expired(database, row[0])
