"""The notices apps send Atlas's receivers: each one refused before anything was read,
kept 7 days with its provider, route and reason and never its content; and when
each provider's last notice was taken, for the alarm that one went silent."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction

KEEP_DAYS = 7
MOST_KEPT_AN_HOUR_ON_A_ROUTE = 100
UNKNOWN_ROUTE = 404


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
) -> bool:
    """Keep a refusal, unless the last hour already kept `MOST_KEPT_AN_HOUR_ON_A_ROUTE` on its
    route (any unknown route of its provider's, for an `UNKNOWN_ROUTE`); whether it was kept. The
    oldest past 7 days go as it is kept."""
    on_its_route = (
        ("status = ?", UNKNOWN_ROUTE)
        if status == UNKNOWN_ROUTE
        else ("route = ? AND status != ?", route[:200], UNKNOWN_ROUTE)
    )
    with transaction(database):
        (this_hour,) = database.execute(
            f"SELECT count(*) FROM rejected_notices WHERE received_at > ? AND provider = ?"
            f" AND {on_its_route[0]}",
            (now - 3600, provider, *on_its_route[1:]),
        ).fetchone()
        if this_hour >= MOST_KEPT_AN_HOUR_ON_A_ROUTE:
            return False
        database.execute(
            "INSERT INTO rejected_notices (provider, route, reason, detail, status, received_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (provider, route[:200], reason, detail[:300], status, now),
        )
        database.execute(
            "DELETE FROM rejected_notices WHERE received_at < ?", (now - KEEP_DAYS * 86400,)
        )
    return True


def taken(database: sqlite3.Connection, provider: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO notices_taken (provider, last_at, total) VALUES (?, ?, 1)"
            " ON CONFLICT(provider) DO UPDATE SET last_at = excluded.last_at, total = total + 1",
            (provider, now),
        )


def rejected(
    database: sqlite3.Connection, *, providers: tuple[str, ...] | None = None, since: float = 0
) -> list[Rejected]:
    """Of these providers (all, with None), newest first."""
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
    return {
        str(provider): float(at)
        for provider, at in database.execute("SELECT provider, last_at FROM notices_taken")
    }
