"""Spans of a source's changes a reader could not read (GLOSSARY: Gap): a lost sync, an expired
token, a subscription that lapsed, with when, why and whether the reader recovered what changed
in it. Kept 90 days, gone with the connection."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

KEEP_DAYS = 90

type Recovered = Literal["yes", "partly", "no"]


@dataclass(frozen=True)
class Gap:
    connection_id: str
    provider: str
    source: str
    resource: str
    from_at: float
    to_at: float
    cause: str
    recovered: Recovered
    recorded_at: float = 0.0


def record(database: sqlite3.Connection, gap: Gap, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO gaps (connection_id, provider, source, resource, from_at, to_at, cause,"
            " recovered, recorded_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                gap.connection_id,
                gap.provider,
                gap.source,
                gap.resource,
                gap.from_at,
                gap.to_at,
                gap.cause[:300],
                gap.recovered,
                now,
            ),
        )


def listed(
    database: sqlite3.Connection, *, sources: tuple[str, ...] | None = None, since: float = 0
) -> list[Gap]:
    """The Gaps recorded since `since`, of these sources (all, with None), newest first."""
    which = f" AND source IN ({','.join('?' * len(sources))})" if sources else ""
    rows = database.execute(
        "SELECT connection_id, provider, source, resource, from_at, to_at, cause, recovered,"
        f" recorded_at FROM gaps WHERE recorded_at >= ?{which}"
        " ORDER BY recorded_at DESC LIMIT 200",
        (since, *(sources or ())),
    ).fetchall()
    return [Gap(*row) for row in rows]


def unrecovered(database: sqlite3.Connection, *, since: float, until: float) -> int:
    """How many Gaps recorded in [since, until) were not fully recovered."""
    (count,) = database.execute(
        "SELECT count(*) FROM gaps WHERE recorded_at >= ? AND recorded_at < ?"
        " AND recovered <> 'yes'",
        (since, until),
    ).fetchone()
    return int(count)


def prune(database: sqlite3.Connection, *, now: float) -> None:
    with transaction(database):
        database.execute("DELETE FROM gaps WHERE recorded_at < ?", (now - KEEP_DAYS * 86400,))
