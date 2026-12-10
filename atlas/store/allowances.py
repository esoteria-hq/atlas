"""Cost reservations and settlement, inherited by task side calls and descendants."""

import sqlite3
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import overload

from atlas import config
from atlas.store import emergency_stop, model_holds, spend_limits, tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import ALLOWANCES


class AllowanceExceeded(Exception):
    pass


class EmergencyStopActive(AllowanceExceeded):
    """Raised when the profile's global emergency stop is active."""

    def __init__(self, reason: str = "") -> None:
        self.reason = reason
        message = f"Emergency stop is active: {reason}" if reason else "Emergency stop is active."
        super().__init__(message)


class SpendLimitExceeded(AllowanceExceeded):
    """Raised when a rolling hourly or daily USD spend cap circuit breaker trips."""

    def __init__(self, hit: spend_limits.SpendLimitHit) -> None:
        self.window = hit.window
        self.spent_usd = hit.spent_usd
        self.cap_usd = hit.cap_usd
        self.resets_at = hit.resets_at
        label = "Hourly" if hit.window == "hourly" else "Daily"
        super().__init__(
            f"{label} spend cap reached (${hit.spent_usd:.2f} / ${hit.cap_usd:.2f} USD)."
        )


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
    now = scope.clock().timestamp()
    policy = config.execution_policy()
    spend_error: SpendLimitExceeded | None = None
    reservation = ""
    with transaction(scope.database):
        stop_state = emergency_stop.status(scope.database)
        if stop_state.active:
            raise EmergencyStopActive(stop_state.reason)
        root = root_task(scope.database, scope.task_id) if scope.task_id else None
        if root and root.stop_requested:
            raise AllowanceExceeded("This task was stopped.")
        if root and _over_cap(scope.database, root.id, amount):
            raise AllowanceExceeded(SPEND_CAP_REACHED)
        if policy.hourly_spend_cap_usd is not None or policy.daily_spend_cap_usd is not None:
            checked = spend_limits.check(scope.database, now=now, amount=amount, policy=policy)
            if checked.hit is not None:
                spend_error = SpendLimitExceeded(checked.hit)
                model_holds.noted(
                    scope.database,
                    str(spend_error),
                    cause=f"{checked.hit.window} spend cap (${checked.hit.cap_usd:.2f} USD)",
                    now=now,
                    raises=True,
                    kind="spend_limit",
                    resets_at=checked.hit.resets_at,
                )
        if spend_error is None:
            reservation = uuid.uuid4().hex
            scope.database.execute(
                "INSERT INTO call_allowances(id,task_id,amount,status,created_at,kind) "
                "VALUES (?,?,?,'reserved',?,?)",
                (reservation, scope.task_id, amount, now, kind),
            )
    if spend_error is not None:
        raise spend_error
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
