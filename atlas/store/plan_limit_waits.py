"""The plan limit a waiting task met: whose, when it resets, and when the task goes on."""

import random
import sqlite3
from dataclasses import dataclass

from atlas.store import task_progress, tasks, waits
from atlas.store.db import transaction


@dataclass(frozen=True)
class PlanLimit:
    """A plan or a program's limit as the user knows it: its name ("Claude", "Codex"), what was said
    of it, and when it resets (Unix seconds; None when it didn't say)."""

    plan: str
    said: str
    resets_at: float | None


@dataclass(frozen=True)
class LimitWait:
    """A task waiting one out: the limit, and when it goes on by itself (None: once the user
    says)."""

    met: PlanLimit
    goes_on_at: float | None


def _none() -> float:
    return 0.0


def wait(
    database: sqlite3.Connection,
    task: tasks.Task,
    met: PlanLimit,
    *,
    now: float,
    by_itself: bool,
    spread: bool = True,
) -> bool:
    """Leave the task waiting on `met`, to go on by itself once it resets (within a minute of it,
    with `spread`, so that not all of the user's work starts at once), or with `by_itself` false
    once the user says. False when the task no longer owns its run."""
    with transaction(database):
        jitter = random.random if spread else _none
        if not task_progress.wait_for_plan(
            database, task, now=now, resets_at=met.resets_at, jitter=jitter
        ):
            return False
        if not by_itself:
            task_progress.reset_retry(database, task.id)
        database.execute(
            "INSERT INTO plan_limit_waits (task_id, plan, said, resets_at, met_at)"
            " VALUES (?, ?, ?, ?, ?) ON CONFLICT (task_id) DO UPDATE SET plan = excluded.plan,"
            " said = excluded.said, resets_at = excluded.resets_at, met_at = excluded.met_at",
            (task.id, met.plan, met.said, met.resets_at, now),
        )
        return True


def of(database: sqlite3.Connection, task: tasks.Task) -> LimitWait | None:
    """What the task waits out now; None when it doesn't wait on a plan."""
    if task.status != "waiting" or task.wait_reason != waits.PLAN_LIMIT:
        return None
    row = database.execute(
        "SELECT plan, said, resets_at, next_at FROM plan_limit_waits"
        " LEFT JOIN task_retries USING (task_id) WHERE task_id = ?",
        (task.id,),
    ).fetchone()
    if row is None:
        return None
    return LimitWait(PlanLimit(str(row[0]), str(row[1]), row[2]), row[3])


def met_in(database: sqlite3.Connection, session_id: str, *, now: float) -> dict[str, float | None]:
    """The limits the chat's newest turn met that hold still, newest first: whose, and until
    when (None when it never said)."""
    return {
        str(plan): resets_at
        for plan, resets_at in database.execute(
            "SELECT plan, resets_at FROM plan_limit_waits WHERE task_id ="
            " (SELECT id FROM tasks WHERE session_id = ? AND parent_id IS NULL"
            " ORDER BY created_at DESC, rowid DESC LIMIT 1)"
            " AND (resets_at IS NULL OR resets_at > ?) ORDER BY met_at DESC",
            (session_id, now),
        )
    }


def go_on_at_the_reset(database: sqlite3.Connection, task: tasks.Task) -> bool:
    """The user chose to wait: the task goes on by itself once its limit resets. False when it waits
    on none, or on one that never said when."""
    waiting = of(database, task)
    if waiting is None or waiting.met.resets_at is None:
        return False
    with transaction(database):
        database.execute(
            "INSERT INTO task_retries (task_id, attempts, next_at) VALUES (?, 1, ?)"
            " ON CONFLICT (task_id) DO UPDATE SET next_at = excluded.next_at",
            (task.id, waiting.met.resets_at),
        )
    return True


def go_on_now(database: sqlite3.Connection, session_id: str, *, now: float) -> bool:
    """The chat has something else to run on: its turn waiting on a plan goes on. False when it has
    none."""
    task = tasks.latest_top_level(database, session_id)
    if task is None or task.status != "waiting" or task.wait_reason != waits.PLAN_LIMIT:
        return False
    with transaction(database):
        task_progress.reset_retry(database, task.id)
        tasks.wake_waiting(database, [task.id], waits.PLAN_LIMIT, now=now)
    return True
