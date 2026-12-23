"""Links between surfaced ambient execution cards / briefs and the Primary teammate message that
delivered them."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class PrimaryDelivery:
    """One recorded delivery of a surfaced card or brief into Primary's persistent chat."""

    task_id: str
    teammate_id: str
    session_id: str
    message_id: int
    delivered_at: float


def record(database: sqlite3.Connection, delivery: PrimaryDelivery) -> bool:
    """Record a card's delivery into Primary's chat once. Returns True if inserted, False if
    already recorded."""
    cursor = database.execute(
        "INSERT OR IGNORE INTO primary_deliveries"
        "(task_id, teammate_id, session_id, message_id, delivered_at) "
        "VALUES(?, ?, ?, ?, ?)",
        (
            delivery.task_id,
            delivery.teammate_id,
            delivery.session_id,
            delivery.message_id,
            delivery.delivered_at,
        ),
    )
    return cursor.rowcount > 0


def find(database: sqlite3.Connection, task_id: str) -> PrimaryDelivery | None:
    """Return the Primary delivery link for `task_id`, or None if never delivered to Primary."""
    row = database.execute(
        "SELECT task_id, teammate_id, session_id, message_id, delivered_at "
        "FROM primary_deliveries WHERE task_id = ?",
        (task_id,),
    ).fetchone()
    if row is None:
        return None
    return PrimaryDelivery(
        task_id=str(row[0]),
        teammate_id=str(row[1]),
        session_id=str(row[2]),
        message_id=int(row[3]),
        delivered_at=float(row[4]),
    )


def for_tasks(database: sqlite3.Connection, task_ids: Sequence[str]) -> dict[str, PrimaryDelivery]:
    """Batch-load Primary delivery links keyed by `task_id`."""
    unique = sorted({tid for tid in task_ids if tid})
    found: dict[str, PrimaryDelivery] = {}
    for start in range(0, len(unique), 500):
        chunk = unique[start : start + 500]
        marks = ",".join("?" for _ in chunk)
        rows = database.execute(
            "SELECT task_id, teammate_id, session_id, message_id, delivered_at "
            f"FROM primary_deliveries WHERE task_id IN ({marks})",
            chunk,
        ).fetchall()
        for row in rows:
            delivery = PrimaryDelivery(
                task_id=str(row[0]),
                teammate_id=str(row[1]),
                session_id=str(row[2]),
                message_id=int(row[3]),
                delivered_at=float(row[4]),
            )
            found[delivery.task_id] = delivery
    return found


def delivered_to_session(
    database: sqlite3.Connection,
    session_id: str,
    *,
    up_to: float | None = None,
) -> list[PrimaryDelivery]:
    """Return Primary deliveries routed to `session_id`, optionally capped at
    `delivered_at <= up_to`."""
    if up_to is None:
        rows = database.execute(
            "SELECT task_id, teammate_id, session_id, message_id, delivered_at "
            "FROM primary_deliveries WHERE session_id = ? "
            "ORDER BY delivered_at ASC, task_id ASC",
            (session_id,),
        ).fetchall()
    else:
        rows = database.execute(
            "SELECT task_id, teammate_id, session_id, message_id, delivered_at "
            "FROM primary_deliveries WHERE session_id = ? AND delivered_at <= ? "
            "ORDER BY delivered_at ASC, task_id ASC",
            (session_id, up_to),
        ).fetchall()
    return [
        PrimaryDelivery(
            task_id=str(row[0]),
            teammate_id=str(row[1]),
            session_id=str(row[2]),
            message_id=int(row[3]),
            delivered_at=float(row[4]),
        )
        for row in rows
    ]
