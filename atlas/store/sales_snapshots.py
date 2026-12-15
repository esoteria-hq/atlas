"""Weekly Sales pipeline snapshots for real W1..W8 velocity trends."""

from __future__ import annotations

import datetime
import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class PipelineSnapshot:
    week_key: str
    currency: str
    total_amount: float
    deal_count: int
    closing_amount: float
    closing_count: int
    updated_at: float


def week_key_for(day: datetime.date) -> str:
    """ISO week identifier like `2026-W50`, lexicographically sortable across years."""
    iso_year, iso_week, _ = day.isocalendar()
    return f"{iso_year}-W{iso_week:02d}"


def upsert_week(database: sqlite3.Connection, snapshot: PipelineSnapshot) -> None:
    """Record or refresh one ISO week's open pipeline rollup for `snapshot.currency`."""
    with transaction(database):
        database.execute(
            "INSERT INTO sales_pipeline_snapshots "
            "(week_key, currency, total_amount, deal_count, closing_amount, closing_count, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(week_key, currency) DO UPDATE SET "
            "total_amount = excluded.total_amount, "
            "deal_count = excluded.deal_count, "
            "closing_amount = excluded.closing_amount, "
            "closing_count = excluded.closing_count, "
            "updated_at = excluded.updated_at",
            (
                snapshot.week_key,
                snapshot.currency.upper(),
                float(snapshot.total_amount),
                int(snapshot.deal_count),
                float(snapshot.closing_amount),
                int(snapshot.closing_count),
                float(snapshot.updated_at),
            ),
        )


def recent_weeks(
    database: sqlite3.Connection,
    currency: str,
    *,
    limit: int = 8,
) -> list[PipelineSnapshot]:
    """Up to `limit` most recent ISO week snapshots for `currency`, ordered oldest to newest."""
    rows = database.execute(
        "SELECT week_key, currency, total_amount, deal_count, closing_amount, closing_count, "
        "updated_at FROM sales_pipeline_snapshots "
        "WHERE currency = ? ORDER BY week_key DESC LIMIT ?",
        (currency.upper(), max(1, limit)),
    ).fetchall()
    ordered = list(reversed(rows))
    return [
        PipelineSnapshot(
            week_key=str(row[0]),
            currency=str(row[1]),
            total_amount=float(row[2]),
            deal_count=int(row[3]),
            closing_amount=float(row[4]),
            closing_count=int(row[5]),
            updated_at=float(row[6]),
        )
        for row in ordered
    ]
