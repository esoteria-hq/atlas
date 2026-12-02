"""The notices apps send Atlas's receivers: each one refused before anything was read (GLOSSARY:
Rejected notice), kept 7 days with its provider, route and reason and never its content; and when
each provider's last notice was taken, for the alarm that one went silent."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction

KEEP_DAYS = 7


@dataclass(frozen=True)
class Rejected:
    provider: str
    route: str
    reason: str
    detail: str
    status: int
    received_at: float


def refused(
    database: sqlite3.Connection,
    provider: str,
    route: str,
    reason: str,
    *,
    status: int,
    detail: str = "",
    now: float,
) -> None:
    """Keep a refusal; the oldest past 7 days go as it is kept."""
    with transaction(database):
        database.execute(
            "INSERT INTO rejected_notices (provider, route, reason, detail, status, received_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (provider, route[:200], reason, detail[:300], status, now),
        )
        database.execute(
            "DELETE FROM rejected_notices WHERE received_at < ?", (now - KEEP_DAYS * 86400,)
        )


def taken(database: sqlite3.Connection, provider: str, *, now: float) -> None:
    """A notice of `provider` was taken now."""
    with transaction(database):
        database.execute(
            "INSERT INTO notices_taken (provider, last_at, total) VALUES (?, ?, 1)"
            " ON CONFLICT(provider) DO UPDATE SET last_at = excluded.last_at, total = total + 1",
            (provider, now),
        )


def rejected(
    database: sqlite3.Connection, *, providers: tuple[str, ...] | None = None, since: float = 0
) -> list[Rejected]:
    """The refusals kept, of these providers (all, with None), newest first."""
    which = f" AND provider IN ({','.join('?' * len(providers))})" if providers else ""
    rows = database.execute(
        "SELECT provider, route, reason, detail, status, received_at FROM rejected_notices"
        f" WHERE received_at >= ?{which} ORDER BY received_at DESC LIMIT 500",
        (since, *(providers or ())),
    ).fetchall()
    return [Rejected(*row) for row in rows]


def refused_counts(database: sqlite3.Connection, *, since: float, until: float) -> dict[str, int]:
    """How many each provider's receivers refused in [since, until)."""
    rows = database.execute(
        "SELECT provider, count(*) FROM rejected_notices WHERE received_at >= ? AND received_at < ?"
        " GROUP BY provider",
        (since, until),
    ).fetchall()
    return {str(provider): int(count) for provider, count in rows}


def last_taken(database: sqlite3.Connection) -> dict[str, float]:
    """When each provider's last notice was taken."""
    return {
        str(provider): float(at)
        for provider, at in database.execute("SELECT provider, last_at FROM notices_taken")
    }
