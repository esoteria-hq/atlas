"""A routine the user set up that is stuck: its reason and its one fix,
set by the Coordinator's confirm, cleared by the fix. No run starts while it is
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md)."""

import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Literal, cast

type Fix = Literal["connect", "take_over", "try_again", "answer"]

_AUTH_ERROR = re.compile(
    r"\b(?:401|403|unauthorized|unauthenticated|auth(?:entication|orization)?\s+"
    r"(?:error|failed|expired|required)|token\s+expired|sign[\s-]?in|log[\s-]?in\s+required|"
    r"re-?connect|credentials?\s+(?:expired|invalid|missing)|oauth|session\s+expired|"
    r"access\s+denied)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Stuck:
    reason: str
    fix: Fix
    connector: str | None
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


def _disconnected_connector(
    database: sqlite3.Connection, trigger_json: str, result: str
) -> str | None:
    from atlas.store import connections

    try:
        parsed: object = json.loads(trigger_json)
    except ValueError:
        parsed = {}
    if isinstance(parsed, dict):
        trigger = cast(dict[str, object], parsed)
        conn_id = trigger.get("connection_id")
        if isinstance(conn_id, str) and conn_id:
            for conn in connections.list_connections(database):
                if conn.id == conn_id and conn.state != "connected":
                    return conn.provider
        source = trigger.get("source")
        if isinstance(source, str) and source and not connections.all_connected(database, source):
            return source
    lowered = result.casefold()
    for conn in connections.list_connections(database):
        if conn.state != "connected" and (
            conn.provider.casefold() in lowered or conn.app_name.casefold() in lowered
        ):
            return conn.provider
    return None


def stick_teammate_routine_on_failure(
    database: sqlite3.Connection, task_id: str, result: str, now: float
) -> bool:
    """In the caller's transaction: stick a Teammate-owned routine after an auth/sign-in failure
    or two consecutive failed runs so it stops burning runs and wakes its owning Teammate."""
    row = database.execute(
        "SELECT r.id, r.trigger_json, t.toolset "
        "FROM execution_cards c "
        "JOIN routines r ON r.id = c.routine_id "
        "JOIN tasks t ON t.id = c.task_id "
        "WHERE c.task_id = ? AND c.origin_kind = 'routine' "
        "AND r.teammate_id IS NOT NULL AND r.deleted = 0 AND r.id NOT LIKE 'brief:%'",
        (task_id,),
    ).fetchone()
    if row is None or row[2] == "routine_dry_run":
        return False
    routine_id, trigger_json = str(row[0]), str(row[1] or "{}")
    auth_error = bool(_AUTH_ERROR.search(result or ""))
    if not auth_error:
        recent = database.execute(
            "SELECT t.status FROM execution_cards c "
            "JOIN tasks t ON t.id = c.task_id "
            "WHERE c.routine_id = ? AND c.origin_kind = 'routine' "
            "AND t.toolset != 'routine_dry_run' "
            "AND t.status IN ('completed', 'failed') "
            "ORDER BY c.scheduled_at DESC, c.rowid DESC LIMIT 2",
            (routine_id,),
        ).fetchall()
        if len(recent) < 2 or any(str(each[0]) != "failed" for each in recent):
            return False
    connector = _disconnected_connector(database, trigger_json, result) if auth_error else None
    fix: Fix = "connect" if connector is not None else "try_again"
    cleaned = result.strip()
    reason = (
        f"Atlas couldn't finish this: {cleaned}" if cleaned else "This routine failed repeatedly."
    )
    stick(database, routine_id, task_id, Stuck(reason=reason, fix=fix, connector=connector), now)
    return True
