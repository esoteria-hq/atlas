"""Persistent profile-wide emergency stop switch: halts all unfinished tasks and blocks new work
across restarts until explicitly released."""

import sqlite3
from dataclasses import dataclass

from atlas.store import tasks
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS


@dataclass(frozen=True)
class EmergencyStopState:
    """Durable state of the profile's global emergency stop."""

    active: bool
    reason: str
    engaged_at: float | None
    engaged_by: str
    released_at: float | None


_INACTIVE = EmergencyStopState(
    active=False,
    reason="",
    engaged_at=None,
    engaged_by="",
    released_at=None,
)


def status(database: sqlite3.Connection) -> EmergencyStopState:
    """Return the persisted emergency stop state."""
    try:
        row = database.execute(
            "SELECT active, reason, engaged_at, engaged_by, released_at "
            "FROM emergency_stop WHERE id=1"
        ).fetchone()
    except sqlite3.OperationalError as error:
        if "no such table: emergency_stop" in str(error):
            return _INACTIVE
        raise
    if row is None:
        return _INACTIVE
    return EmergencyStopState(
        active=bool(row[0]),
        reason=str(row[1]),
        engaged_at=float(row[2]) if row[2] is not None else None,
        engaged_by=str(row[3]),
        released_at=float(row[4]) if row[4] is not None else None,
    )


def is_active(database: sqlite3.Connection) -> bool:
    """Fast single-row check for whether the global emergency stop is active."""
    try:
        row = database.execute("SELECT active FROM emergency_stop WHERE id=1").fetchone()
    except sqlite3.OperationalError as error:
        if "no such table: emergency_stop" in str(error):
            return False
        raise
    return bool(row and row[0])


def refusal_message(database: sqlite3.Connection) -> str | None:
    """Plain refusal reason when emergency stop is active, or None when inactive."""
    current = status(database)
    if not current.active:
        return None
    if current.reason:
        return f"Emergency stop is active: {current.reason}"
    return "Emergency stop is active."


def engage(
    database: sqlite3.Connection,
    *,
    reason: str = "",
    engaged_by: str = "",
    now: float,
) -> tuple[EmergencyStopState, list[str]]:
    """Atomically engage the emergency stop and stop every unfinished task (`ready`, `running`,
    `waiting`), returning the new state and the IDs of tasks that were stopped."""
    cleaned_reason = reason.strip()
    cleaned_by = engaged_by.strip()
    with transaction(database):
        database.execute(
            "INSERT INTO emergency_stop (id, active, reason, engaged_at, engaged_by, released_at) "
            "VALUES (1, 1, ?, ?, ?, NULL) "
            "ON CONFLICT(id) DO UPDATE SET "
            "active=1, reason=excluded.reason, engaged_at=excluded.engaged_at, "
            "engaged_by=excluded.engaged_by, released_at=NULL",
            (cleaned_reason, now, cleaned_by),
        )
        unfinished = [
            str(row[0])
            for row in database.execute(
                f"SELECT id FROM tasks WHERE status IN {TASKS.sql('unfinished')} "
                "ORDER BY created_at, id"
            ).fetchall()
        ]
        handled: set[str] = set()
        for task_id in unfinished:
            if task_id in handled:
                continue
            handled.update(tasks.stop(database, task_id, now=now, cancel_routines=False))
        state = status(database)
    return state, unfinished


def release(database: sqlite3.Connection, *, now: float) -> EmergencyStopState:
    """Release the emergency stop so new work can be admitted again."""
    with transaction(database):
        database.execute(
            "INSERT INTO emergency_stop (id, active, reason, engaged_at, engaged_by, released_at) "
            "VALUES (1, 0, '', NULL, '', ?) "
            "ON CONFLICT(id) DO UPDATE SET active=0, released_at=excluded.released_at",
            (now,),
        )
        return status(database)
