"""A routine the user set up that is stuck (GLOSSARY: Stuck routine): its reason and its one fix,
set by the Coordinator's confirm, cleared by the fix. No run starts while it is
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

type Fix = Literal["connect", "take_over", "try_again", "answer"]


@dataclass(frozen=True)
class Stuck:
    reason: str
    fix: Fix
    connector: str | None
    # What it asks the user, for the fix `answer`.
    question: str | None = None


def stick(
    database: sqlite3.Connection,
    routine_id: str,
    task_id: str,
    stuck: Stuck,
    now: float,
) -> None:
    """In the caller's transaction: the routine is stuck on `stuck`, the newest reason kept."""
    database.execute(
        "INSERT INTO routine_stuck(routine_id,task_id,reason,fix,connector,question,stuck_at) "
        "VALUES(?,?,?,?,?,?,?) ON CONFLICT(routine_id) DO UPDATE SET task_id=excluded.task_id,"
        "reason=excluded.reason,fix=excluded.fix,connector=excluded.connector,"
        "question=excluded.question,stuck_at=excluded.stuck_at",
        (routine_id, task_id, stuck.reason, stuck.fix, stuck.connector, stuck.question, now),
    )


def find(database: sqlite3.Connection, routine_id: str) -> Stuck | None:
    row = database.execute(
        "SELECT reason,fix,connector,question FROM routine_stuck WHERE routine_id=?",
        (routine_id,),
    ).fetchone()
    return Stuck(*row) if row else None


def stuck_on(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The run whose report got the routine stuck, while it is."""
    row = database.execute(
        "SELECT task_id FROM routine_stuck WHERE routine_id=?", (routine_id,)
    ).fetchone()
    return row[0] if row else None


def fixed(database: sqlite3.Connection, routine_id: str, now: float) -> None:
    """In the caller's transaction: the user's fix took; the routine is no longer stuck and runs
    once at once (`to_run`)."""
    clear(database, routine_id)
    database.execute(
        "INSERT OR REPLACE INTO routine_fixed(routine_id,fixed_at) VALUES(?,?)", (routine_id, now)
    )


def to_run(database: sqlite3.Connection) -> list[str]:
    """The routines fixed since they last ran, oldest fix first."""
    return [
        row[0] for row in database.execute("SELECT routine_id FROM routine_fixed ORDER BY fixed_at")
    ]


def ran(database: sqlite3.Connection, routine_id: str) -> None:
    database.execute("DELETE FROM routine_fixed WHERE routine_id=?", (routine_id,))


def waiting_on_a_connection(database: sqlite3.Connection) -> list[tuple[str, str, float]]:
    """Each routine stuck until the user reconnects an app: its id, the app and since when."""
    return [
        (row[0], row[1], row[2])
        for row in database.execute(
            "SELECT routine_id,connector,stuck_at FROM routine_stuck WHERE fix='connect' "
            "AND connector IS NOT NULL"
        )
    ]


def clear(database: sqlite3.Connection, routine_id: str) -> bool:
    """In the caller's transaction: the routine is no longer stuck; whether it was."""
    return (
        database.execute("DELETE FROM routine_stuck WHERE routine_id=?", (routine_id,)).rowcount > 0
    )
