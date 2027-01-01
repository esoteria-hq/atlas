"""The plan limit a waiting task met: whose, when it resets, and when the task goes on."""

import random
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass
from typing import Literal

from atlas.config_supplies import AtPlanLimit
from atlas.store import task_progress, tasks, waits
from atlas.store.db import transaction


@dataclass(frozen=True)
class PlanLimit:
    """A plan or a program's limit as the user knows it: its name ("Claude", "Codex"), what was said
    of it, and when it resets (Unix seconds; None when it didn't say). `ask_again_at`: when another
    plan that didn't say may have room, so the work is tried by then."""

    plan: str
    said: str
    resets_at: float | None
    ask_again_at: float | None = None


@dataclass(frozen=True)
class LimitWait:
    """A task waiting one out: the limit, and when it goes on by itself (None: once the user
    says)."""

    met: PlanLimit
    goes_on_at: float | None


# How a waiting task goes on: by itself once its limit resets, at once or, so that not all of the
# user's work starts together, within a minute of it; or only once the user says.
type GoesOn = Literal["at_once", "about_then", "once_told"]


def _tried_at(met: PlanLimit) -> float | None:
    if met.resets_at is None or met.ask_again_at is None:
        return met.resets_at
    return min(met.resets_at, met.ask_again_at)


def _none() -> float:
    return 0.0


def wait(
    database: sqlite3.Connection,
    task: tasks.Task,
    met: PlanLimit,
    *,
    now: float,
    goes_on: GoesOn,
) -> bool:
    """Leave the task waiting on `met`, unless the user chose to wait this turn out already. False
    when the task no longer owns its run."""
    with transaction(database):
        jitter = random.random if goes_on == "about_then" else _none
        if not task_progress.wait_for_plan(
            database, task, now=now, resets_at=_tried_at(met), jitter=jitter
        ):
            return False
        chosen = database.execute(
            "SELECT 1 FROM plan_limit_waits WHERE task_id = ? AND user_waits = 1", (task.id,)
        ).fetchone()
        if goes_on == "once_told" and chosen is None:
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
        _go_on_at(database, task.id, waiting.met.resets_at)
        database.execute("UPDATE plan_limit_waits SET user_waits = 1 WHERE task_id = ?", (task.id,))
    return True


def _go_on_at(database: sqlite3.Connection, task_id: str, at: float) -> None:
    database.execute(
        "INSERT INTO task_retries (task_id, attempts, next_at) VALUES (?, 1, ?)"
        " ON CONFLICT (task_id) DO UPDATE SET next_at = excluded.next_at",
        (task_id, at),
    )


def go_on_now(database: sqlite3.Connection, session_id: str, *, now: float) -> bool:
    """The chat has something else to run on: its turn waiting on a plan goes on. False when it has
    none."""
    task = tasks.latest_top_level(database, session_id)
    if task is None or task.status != "waiting" or task.wait_reason != waits.PLAN_LIMIT:
        return False
    _wake(database, task.id, now=now)
    return True


def _wake(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    with transaction(database):
        task_progress.reset_retry(database, task_id)
        database.execute("UPDATE plan_limit_waits SET user_waits = 0 WHERE task_id = ?", (task_id,))
        tasks.wake_waiting(database, [task_id], waits.PLAN_LIMIT, now=now)


_WAITING = (
    "FROM plan_limit_waits JOIN tasks ON tasks.id = task_id"
    " LEFT JOIN task_retries USING (task_id)"
    " WHERE status = 'waiting' AND wait_reason = ? AND stop_requested = 0"
)


def on_the_user(database: sqlite3.Connection) -> set[str]:
    """The tasks waiting for the user to say how to go on: nothing else will wake them."""
    rows = database.execute(f"SELECT task_id {_WAITING} AND next_at IS NULL", (waits.PLAN_LIMIT,))
    return {row[0] for row in rows}


def chats(database: sqlite3.Connection) -> set[str]:
    """The chats' own turns waiting on a limit, scheduled or not."""
    rows = database.execute(
        f"SELECT task_id {_WAITING} AND trigger = 'chat' AND parent_id IS NULL", (waits.PLAN_LIMIT,)
    )
    return {row[0] for row in rows}


def waiting_on(database: sqlite3.Connection, plans: Collection[str]) -> set[str]:
    """Tasks currently waiting on a plan limit whose `plan` is in `plans`."""
    if not plans:
        return set()
    marks = ",".join("?" for _ in plans)
    rows = database.execute(
        f"SELECT task_id {_WAITING} AND plan IN ({marks})",
        (waits.PLAN_LIMIT, *plans),
    )
    return {row[0] for row in rows}


def choice_made(
    database: sqlite3.Connection, choice: AtPlanLimit, plans: Collection[str], *, now: float
) -> None:
    """The user changed what happens at a limit, so what waits follows it: told to switch, a turn
    on one of `plans` tries the others now; told either that or to wait, one that waited for the
    user goes on at the reset."""
    if choice == "ask":
        return
    found = database.execute(
        f"SELECT task_id, plan, resets_at, next_at {_WAITING}", (waits.PLAN_LIMIT,)
    ).fetchall()
    for task_id, plan, resets_at, next_at in found:
        if choice == "switch" and plan in plans:
            _wake(database, task_id, now=now)
        elif next_at is None and resets_at is not None:
            with transaction(database):
                _go_on_at(database, task_id, resets_at)
