"""Delegated Atlas Code runs launched by persistent Teammates.

Each row binds one Atlas Code task (`code_task_id`) inside a Code session (`code_session_id`) to
the Teammate that delegated it (`teammate_id`) and, when that Teammate was handling an inbound
Teammate handoff, the requesting Teammate to report back to (`reply_to_teammate_id`).
"""

from __future__ import annotations

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas.store.db import transaction

type CodeRunTaskStatus = Literal["completed", "failed", "stopped", "waiting"]

_COLUMNS = (
    "id, code_session_id, code_task_id, teammate_id, reply_to_teammate_id, "
    "reply_to_teammate_name, title, created_at, delivered_at, waiting_notified_key, "
    "routine_id, routine_name"
)


@dataclass(frozen=True)
class RoutineOrigin:
    """The routine that launched a delegated Atlas Code turn."""

    name: str
    id: str | None = None


@dataclass(frozen=True)
class NewCodeRun:
    """Fields required to record a delegated Atlas Code turn."""

    code_session_id: str
    code_task_id: str
    teammate_id: str
    title: str = ""
    reply_to_teammate_id: str | None = None
    reply_to_teammate_name: str | None = None
    routine: RoutineOrigin | None = None


@dataclass(frozen=True)
class TeammateCodeRun:
    """One Atlas Code turn delegated by a persistent Teammate."""

    id: str
    code_session_id: str
    code_task_id: str
    teammate_id: str
    reply_to_teammate_id: str | None = None
    reply_to_teammate_name: str | None = None
    title: str = ""
    created_at: float = 0.0
    delivered_at: float | None = None
    waiting_notified_key: str | None = None
    routine: RoutineOrigin | None = None

    @property
    def routine_id(self) -> str | None:
        return self.routine.id if self.routine is not None else None

    @property
    def routine_name(self) -> str | None:
        return self.routine.name if self.routine is not None and self.routine.name else None


@dataclass(frozen=True)
class PendingCodeDelivery:
    """A delegated Atlas Code run whose task reached a terminal or waiting state."""

    run: TeammateCodeRun
    task_status: CodeRunTaskStatus
    task_result: str
    wait_reason: str | None


def _from_row(row: tuple[Any, ...]) -> TeammateCodeRun:
    routine_id = str(row[10]) if row[10] is not None else None
    routine_name = str(row[11]) if row[11] is not None else None
    routine = (
        RoutineOrigin(name=routine_name or "", id=routine_id)
        if routine_id is not None or routine_name is not None
        else None
    )
    return TeammateCodeRun(
        id=str(row[0]),
        code_session_id=str(row[1]),
        code_task_id=str(row[2]),
        teammate_id=str(row[3]),
        reply_to_teammate_id=str(row[4]) if row[4] is not None else None,
        reply_to_teammate_name=str(row[5]) if row[5] is not None else None,
        title=str(row[6] or ""),
        created_at=float(row[7]),
        delivered_at=float(row[8]) if row[8] is not None else None,
        waiting_notified_key=str(row[9]) if row[9] is not None else None,
        routine=routine,
    )


def record(database: sqlite3.Connection, new_run: NewCodeRun, *, now: float) -> TeammateCodeRun:
    """Record a new delegated Atlas Code turn to be delivered back to its Teammate on end."""
    run_id = f"tcr_{uuid.uuid4().hex[:16]}"
    routine_id = new_run.routine.id if new_run.routine is not None else None
    routine_name = (
        new_run.routine.name.strip()
        if new_run.routine is not None and new_run.routine.name.strip()
        else None
    )
    with transaction(database):
        database.execute(
            "INSERT INTO teammate_code_runs ("
            "id, code_session_id, code_task_id, teammate_id, reply_to_teammate_id, "
            "reply_to_teammate_name, title, created_at, routine_id, routine_name"
            ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                new_run.code_session_id,
                new_run.code_task_id,
                new_run.teammate_id,
                new_run.reply_to_teammate_id,
                new_run.reply_to_teammate_name,
                new_run.title.strip(),
                now,
                routine_id,
                routine_name,
            ),
        )
    found = find_by_task(database, new_run.code_task_id)
    assert found is not None
    return found


def find_by_task(database: sqlite3.Connection, code_task_id: str) -> TeammateCodeRun | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammate_code_runs WHERE code_task_id = ?",
        (code_task_id,),
    ).fetchone()
    return _from_row(row) if row is not None else None


def latest_for_session(
    database: sqlite3.Connection, code_session_id: str
) -> TeammateCodeRun | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM teammate_code_runs WHERE code_session_id = ? "
        "ORDER BY created_at DESC, rowid DESC LIMIT 1",
        (code_session_id,),
    ).fetchone()
    return _from_row(row) if row is not None else None


def pending_deliveries(database: sqlite3.Connection) -> list[PendingCodeDelivery]:
    """Undelivered delegated coding runs whose underlying task finished or paused waiting."""
    rows = database.execute(
        "SELECT r.id, r.code_session_id, r.code_task_id, r.teammate_id, "
        "r.reply_to_teammate_id, r.reply_to_teammate_name, r.title, r.created_at, "
        "r.delivered_at, r.waiting_notified_key, r.routine_id, r.routine_name, "
        "t.status, t.result, t.wait_reason "
        "FROM teammate_code_runs r "
        "JOIN tasks t ON t.id = r.code_task_id "
        "JOIN teammates tm ON tm.id = r.teammate_id "
        "WHERE r.delivered_at IS NULL "
        "AND tm.deleted = 0 "
        "AND t.status IN ('completed', 'failed', 'stopped', 'waiting') "
        "ORDER BY r.created_at ASC, r.rowid ASC"
    ).fetchall()
    return [
        PendingCodeDelivery(
            run=_from_row(row[:12]),
            task_status=cast(CodeRunTaskStatus, str(row[12])),
            task_result=str(row[13] or ""),
            wait_reason=str(row[14]) if row[14] is not None else None,
        )
        for row in rows
    ]


def claim_delivery(database: sqlite3.Connection, run_id: str, *, now: float) -> bool:
    """Atomically mark `run_id` delivered; returns False when already claimed."""
    with transaction(database):
        cur = database.execute(
            "UPDATE teammate_code_runs SET delivered_at = ? WHERE id = ? AND delivered_at IS NULL",
            (now, run_id),
        )
    return cur.rowcount > 0


def claim_waiting_notice(database: sqlite3.Connection, run_id: str, waiting_key: str) -> bool:
    """Atomically record that a waiting state (`waiting_key`) was delivered for `run_id`."""
    cleaned = waiting_key.strip()
    if not cleaned:
        return False
    with transaction(database):
        cur = database.execute(
            "UPDATE teammate_code_runs SET waiting_notified_key = ? "
            "WHERE id = ? AND delivered_at IS NULL AND COALESCE(waiting_notified_key, '') != ?",
            (cleaned, run_id, cleaned),
        )
    return cur.rowcount > 0
