"""Durable loop-guardrail counts and delayed retry eligibility: a busy model provider's, and the
user's own plan's at its usage limit."""

import logging
import random
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from atlas.config import execution_policy
from atlas.store import tasks
from atlas.store.db import transaction

logger = logging.getLogger(__name__)

# A task's first wait after its model call fails; each later one doubles.
FIRST_WAIT_SECONDS = 5.0
# Once its fast tries are used up, Atlas's own work waits a provider's outage out, waiting for
# the retry delay instead of calling it in a loop: a minute, doubling to ten, until a day after
# its first failure. Live 2026-11-07 DeepSeek was overloaded for about two hours and eleven
# cards stayed paused on the user after it came back.
OUTAGE_FIRST_WAIT_SECONDS = 60.0
OUTAGE_MOST_WAIT_SECONDS = 600.0
OUTAGE_SECONDS = 86_400.0
# Where someone is waiting on the answer: past the fast tries they hear why at once.
SOMEONE_WAITING = frozenset({"chat", "compose"})
# How much longer than an API asked (Retry-After) a wait may be, so tasks it refused together
# don't all come back in the same second.
ASKED_WAIT_SPREAD = 0.1
# How long past the reset the user's plan named its held work waits at most, for the same reason.
PLAN_RESET_SPREAD = 60.0


# What a loop-guardrail refusal sets aside: the call's arguments, or its whole tool.
type Covers = Literal["call", "tool"]


@dataclass(frozen=True)
class Observation:
    """One call the loop guardrails counted: what it asked and what came back (hashes), whether it
    failed or changes something, and what a refusal set aside (None for a call that ran)."""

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

    The wait doubles from FIRST_WAIT_SECONDS, `jitter` (0 to 1) placing it between half of that
    and all of it, and is never shorter than the `asked` seconds the API asked for (Retry-After),
    which the jitter lengthens by at most ASKED_WAIT_SPREAD. The fast tries end at
    `model_api_attempts`, or `most` when the call's route gives fewer, or when the next would
    start past `model_retry_seconds` after the first failure since the last success. A chat or
    Compose then pauses; Atlas's own work waits on, from OUTAGE_FIRST_WAIT_SECONDS doubling to
    OUTAGE_MOST_WAIT_SECONDS, and pauses only OUTAGE_SECONDS after that first failure."""
    # Read before the transaction, which holds the database's write lock.
    policy = execution_policy()
    tries = policy.model_api_attempts if most is None else min(most, policy.model_api_attempts)
    with transaction(database):
        if not tasks.owned(database, task, now=now):
            return False
        row = database.execute(
            "SELECT attempts,failed_at FROM task_retries LEFT JOIN task_retry_starts "
            "USING (task_id) WHERE task_id=?",
            (task.id,),
        ).fetchone()
        attempts = (row[0] if row else 0) + 1
        first_failed = row[1] if row and row[1] is not None else now
        spread = jitter()
        wait = FIRST_WAIT_SECONDS * 2 ** (attempts - 1) * (1 + spread) / 2
        if asked is not None:
            wait = max(wait, asked * (1 + ASKED_WAIT_SPREAD * spread))
        state = "provider-backoff"
        if attempts >= tries or now + wait > first_failed + policy.model_retry_seconds:
            if task.trigger in SOMEONE_WAITING or now >= first_failed + OUTAGE_SECONDS:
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
    """Set the task, whose run met the user's own Claude or ChatGPT plan at its usage limit (or
    their own key's free allowance for the day used up), to be tried again once the plan resets:
    at `resets_at` (Unix seconds), when the plan named a reset still to come, and up to
    PLAN_RESET_SPREAD after it (`jitter`, 0 to 1); otherwise from OUTAGE_FIRST_WAIT_SECONDS
    doubling to OUTAGE_MOST_WAIT_SECONDS, as work waits out a busy model. It waits `plan-limit`
    and is never paused, however long the limit lasts: it passes by itself. False when the task
    no longer owns its run."""
    with transaction(database):
        if not tasks.owned(database, task, now=now):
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


# The tasks whose model call failed and whose retry the model hasn't answered yet: waiting on the
# busy provider or the user's plan, or woken for the retry (`wake`) and not yet picked up.
# `reset_retry` ends it.
RETRYING = "id IN (SELECT task_id FROM task_retries)"

# The tasks waiting on a busy provider or the user's plan whose retry is due by `?` (now).
_RETRY_DUE = (
    "status='waiting' AND wait_reason IN ('provider','plan-limit') AND stop_requested=0 "
    "AND id IN (SELECT task_id FROM task_retries WHERE next_at<=?)"
)


def wake(database: sqlite3.Connection, *, now: float) -> None:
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
    """Whether the task's model call failed and its retry hasn't been answered yet (`RETRYING`)."""
    return (
        database.execute(f"SELECT 1 FROM tasks WHERE id=? AND {RETRYING}", (task_id,)).fetchone()
        is not None
    )


def reset_retry(database: sqlite3.Connection, task_id: str) -> None:
    with transaction(database):
        database.execute("DELETE FROM task_retries WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_retry_starts WHERE task_id=?", (task_id,))
