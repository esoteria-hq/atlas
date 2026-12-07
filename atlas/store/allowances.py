"""Cost reservations and settlement, inherited by task side calls and descendants."""

import sqlite3
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import overload

from atlas.store import tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import ALLOWANCES


class AllowanceExceeded(Exception):
    pass


COMPUTER = "computer"
IMAGE = "image"

SPEND_CAP_REACHED = "This run reached its spending limit."


@dataclass(frozen=True)
class ExecutionAllowance:
    """What a cost is charged to: the task's family (`task_id`), or the profile alone (None), its
    reservations stamped by `clock`."""

    database: sqlite3.Connection
    task_id: str | None
    clock: Callable[[], datetime]


execution_allowance: ContextVar[ExecutionAllowance | None] = ContextVar(
    "execution_allowance", default=None
)


def root_task(database: sqlite3.Connection, task_id: str) -> tasks.Task:
    task = tasks.find(database, task_id)
    assert task is not None
    return tasks.root(database, task)


@overload
def of_profile(
    database: sqlite3.Connection, clock: Callable[[], datetime]
) -> ExecutionAllowance: ...
@overload
def of_profile(
    database: sqlite3.Connection | None, clock: Callable[[], datetime]
) -> ExecutionAllowance | None: ...
def of_profile(
    database: sqlite3.Connection | None, clock: Callable[[], datetime]
) -> ExecutionAllowance | None:
    """The profile's own allowance, which a cost outside any task is charged to."""
    return None if database is None else ExecutionAllowance(database, None, clock)


def reserve(
    amount: float, *, profile: ExecutionAllowance | None = None, kind: str = "model"
) -> tuple[ExecutionAllowance, str] | None:
    scope = execution_allowance.get() or profile
    if scope is None:
        return None
    with transaction(scope.database):
        root = root_task(scope.database, scope.task_id) if scope.task_id else None
        if root and root.stop_requested:
            raise AllowanceExceeded("This task was stopped.")
        if root and _over_cap(scope.database, root.id, amount):
            raise AllowanceExceeded(SPEND_CAP_REACHED)
        reservation = uuid.uuid4().hex
        scope.database.execute(
            "INSERT INTO call_allowances(id,task_id,amount,status,created_at,kind) "
            "VALUES (?,?,?,'reserved',?,?)",
            (reservation, scope.task_id, amount, scope.clock().timestamp(), kind),
        )
    return scope, reservation


def settle(reservation: tuple[ExecutionAllowance, str] | None, actual: float | None) -> None:
    if reservation is None:
        return
    scope, reservation_id = reservation
    with transaction(scope.database):
        changed = ALLOWANCES.move(
            scope.database,
            reservation_id,
            "billed" if actual is not None else "uncertain",
            sets={"actual_usd": actual, "settled_at": scope.clock().timestamp()},
        )
        if changed and actual is not None:
            scope.database.execute(
                "UPDATE tasks SET spent_usd=spent_usd+? WHERE id=?", (actual, scope.task_id)
            )


def totals(database: sqlite3.Connection, task_id: str) -> tuple[float, float]:
    row = database.execute(
        "WITH RECURSIVE children(id) AS (SELECT ? UNION ALL SELECT tasks.id FROM tasks "
        "JOIN children ON tasks.parent_id=children.id) "
        "SELECT COALESCE(SUM(actual_usd),0),COALESCE(SUM(CASE WHEN status IN "
        f"{ALLOWANCES.sql('unsettled')} THEN amount ELSE 0 END),0) FROM call_allowances "
        "WHERE task_id IN "
        "(SELECT id FROM children)",
        (task_id,),
    ).fetchone()
    return row[0], row[1]


def settle_interrupted(database: sqlite3.Connection, *, now: float) -> None:
    """At start, before any call: each hold left calling stays counted at what it holds
    (docs/adr/2026-10-10-paid-work-reserves-the-family-allowance.md)."""
    with transaction(database):
        left = database.execute(
            "SELECT id FROM call_allowances WHERE status='reserved' AND kind!=?", (COMPUTER,)
        ).fetchall()
        for (reservation,) in left:
            ALLOWANCES.move(database, reservation, "uncertain", sets={"settled_at": now})


def set_spend_cap(database: sqlite3.Connection, task_id: str, dollars: float) -> None:
    """No model call starts that could take the task and every task under it past the cap."""
    with transaction(database):
        database.execute("UPDATE tasks SET spend_cap_usd=? WHERE id=?", (dollars, task_id))


def _over_cap(database: sqlite3.Connection, root_id: str, amount: float) -> bool:
    (cap,) = database.execute("SELECT spend_cap_usd FROM tasks WHERE id=?", (root_id,)).fetchone()
    if cap is None:
        return False
    billed, pending = totals(database, root_id)
    return billed + pending + amount > cap
