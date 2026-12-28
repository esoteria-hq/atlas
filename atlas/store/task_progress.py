"""Durable loop-guardrail counts and delayed retry eligibility: a busy model provider's, and the
user's own plan's at its usage limit."""

import logging
import random
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.config import execution_policy
from atlas.store import run_kind, tasks
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

FIRST_WAIT_SECONDS = 5.0
OUTAGE_FIRST_WAIT_SECONDS = 60.0
OUTAGE_MOST_WAIT_SECONDS = 600.0
OUTAGE_SECONDS = 86_400.0
SOMEONE_WAITING = frozenset({"chat", "compose"})
# The fraction longer than Retry-After a wait may be, so tasks refused together don't all come back
# at once.
ASKED_WAIT_SPREAD = 0.1
PLAN_RESET_SPREAD = 60.0


type Covers = Literal["call", "tool"]


@dataclass(frozen=True)
class Observation:
    name: str
    signature: str
    result: str
    failed: bool
    changes: bool
    refused: Covers | None


def observations(database: sqlite3.Connection, task_id: str, revision: str) -> list[Observation]:
    """The Task's counted calls under this direction, oldest first."""
    rows = database.execute(
        "SELECT operation,fingerprint,result,failed,changes,refused FROM task_progress "
        "WHERE task_id=? AND revision=? ORDER BY id",
        (task_id, revision),
    )
    return [
        Observation(name, signature, result, bool(failed), bool(changes), refused)
        for name, signature, result, failed, changes, refused in rows
    ]


def observe(
    database: sqlite3.Connection, task: tasks.Task, revision: str, observation: Observation
) -> None:
    """Count a call for the execution that still owns the Task."""
    with transaction(database):
        if not tasks.owned(database, task):
            return
        database.execute(
            "INSERT INTO task_progress(task_id,revision,operation,fingerprint,result,failed,"
            "changes,refused) VALUES (?,?,?,?,?,?,?,?)",
            (
                task.id,
                revision,
                observation.name,
                observation.signature,
                observation.result,
                observation.failed,
                observation.changes,
                observation.refused,
            ),
        )
    if observation.refused:
        logger.info(
            "task loop guard task=%s refused=%s operation=%s",
            task.id,
            observation.refused,
            observation.name,
        )


def defer(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    now: float,
    asked: float | None = None,
    most: int | None = None,
    jitter: Callable[[], float] = random.random,
) -> bool:
    """Set the task's failed model call to be tried again later; True when it is, False when the
    task no longer owns its run or its tries are used up, which pauses it `provider-exhausted`.
    The wait is never shorter than `asked`, the API's Retry-After in seconds."""
    policy = execution_policy()
    tries = policy.model_api_attempts if most is None else min(most, policy.model_api_attempts)
    with transaction(database):
        if not tasks.owned(database, task):
            return False
        row = database.execute(
            "SELECT attempts,next_at,failed_at FROM task_retries LEFT JOIN task_retry_starts "
            "USING (task_id) WHERE task_id=?",
            (task.id,),
        ).fetchone()
        attempts = (row[0] if row else 0) + 1
        prev_next_at = float(row[1]) if row and row[1] is not None else None
        first_failed = float(row[2]) if row and row[2] is not None else now
        if prev_next_at is not None and now - prev_next_at > OUTAGE_MOST_WAIT_SECONDS:
            first_failed += now - prev_next_at
        spread = jitter()
        wait = FIRST_WAIT_SECONDS * 2 ** (attempts - 1) * (1 + spread) / 2
        if asked is not None:
            wait = max(wait, asked * (1 + ASKED_WAIT_SPREAD * spread))
        state = "provider-backoff"
        someone_waiting = task.trigger in SOMEONE_WAITING and run_kind.started_by_the_user(
            database, task
        )
        if attempts >= tries or now + wait > first_failed + policy.model_retry_seconds:
            if someone_waiting or now >= first_failed + OUTAGE_SECONDS:
                tasks.pause(database, task, "provider-exhausted")
                return False
            state = "provider-outage"
            longer = max(0, attempts - tries)
            outage = min(OUTAGE_FIRST_WAIT_SECONDS * 2**longer, OUTAGE_MOST_WAIT_SECONDS)
            wait = max(outage * (1 + spread) / 2, asked or 0.0)
        logger.info(
            "task transition task=%s state=%s attempt=%s wait=%.1f",
            task.id,
            state,
            attempts,
            wait,
        )
        database.execute(
            "INSERT INTO task_retries VALUES (?,?,?) ON CONFLICT(task_id) "
            "DO UPDATE SET attempts=excluded.attempts,next_at=excluded.next_at",
            (task.id, attempts, now + wait),
        )
        database.execute(
            "INSERT INTO task_retry_starts VALUES (?,?) ON CONFLICT(task_id) "
            "DO UPDATE SET failed_at=excluded.failed_at",
            (task.id, first_failed),
        )
        database.execute(
            "UPDATE tasks SET wait_reason='provider',updated_at=? WHERE id=?",
            (now, task.id),
        )
        return True


def wait_for_plan(
    database: sqlite3.Connection,
    task: tasks.Task,
    *,
    now: float,
    resets_at: float | None,
    jitter: Callable[[], float] = random.random,
) -> bool:
    """Set the task, whose run met the user's own plan at its usage limit, to be tried again once
    the plan resets (`resets_at`, Unix seconds, spread by `jitter`), else as work waits out a busy
    model. It waits `plan-limit` and is never paused. False when the task no longer owns its run."""
    with transaction(database):
        if not tasks.owned(database, task):
            return False
        row = database.execute(
            "SELECT attempts FROM task_retries WHERE task_id=?", (task.id,)
        ).fetchone()
        attempts = (row[0] if row else 0) + 1
        spread = jitter()
        if resets_at is not None and resets_at > now:
            next_at = resets_at + PLAN_RESET_SPREAD * spread
        else:
            wait = min(OUTAGE_FIRST_WAIT_SECONDS * 2 ** (attempts - 1), OUTAGE_MOST_WAIT_SECONDS)
            next_at = now + wait * (1 + spread) / 2
        logger.info(
            "task transition task=%s state=plan-limit attempt=%s wait=%.1f",
            task.id,
            attempts,
            next_at - now,
        )
        database.execute(
            "INSERT INTO task_retries VALUES (?,?,?) ON CONFLICT(task_id) "
            "DO UPDATE SET attempts=excluded.attempts,next_at=excluded.next_at",
            (task.id, attempts, next_at),
        )
        database.execute(
            "UPDATE tasks SET wait_reason='plan-limit',updated_at=? WHERE id=?", (now, task.id)
        )
        return True


RETRYING = "id IN (SELECT task_id FROM task_retries)"

_RETRY_DUE = (
    "status='waiting' AND wait_reason IN ('provider','plan-limit') AND stop_requested=0 "
    "AND id IN (SELECT task_id FROM task_retries WHERE next_at<=?)"
)


def wake(database: sqlite3.Connection, *, now: float) -> None:
    if (
        database.execute(f"SELECT 1 FROM tasks WHERE {_RETRY_DUE} LIMIT 1", (now,)).fetchone()
        is None
    ):
        return
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='ready',wait_reason=NULL,updated_at=?,"
            f"queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks) WHERE {_RETRY_DUE}",
            (now, now),
        )


def retries_due(database: sqlite3.Connection, *, now: float) -> list[str]:
    """The tasks waiting on a busy provider or the user's plan whose retry is due by `now`: the
    next `wake` wakes them."""
    return [row[0] for row in database.execute(f"SELECT id FROM tasks WHERE {_RETRY_DUE}", (now,))]


def retrying(database: sqlite3.Connection, task_id: str) -> bool:
    return (
        database.execute(f"SELECT 1 FROM tasks WHERE id=? AND {RETRYING}", (task_id,)).fetchone()
        is not None
    )


def reset_retry(database: sqlite3.Connection, task_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM task_retries WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_retry_starts WHERE task_id=?", (task_id,))
