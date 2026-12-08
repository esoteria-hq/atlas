"""Incremental read positions and proven observation health, scoped to each connected product."""

import json
import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction

# A position read again only when its app tells Atlas of a change, never on a timer.
UNTIL_WOKEN = 253402300799.0
# Exponential backoff seconds for consecutive failures (first two retries stay at 60 s).
_BACKOFF_SECONDS = (60.0, 60.0, 120.0, 300.0, 600.0, 900.0)


@dataclass(frozen=True)
class Position:
    connection_id: str
    product: str
    marker: str | None
    cursor: str | None
    next_at: float
    last_observed_at: float | None
    problem: str | None
    catchup_after: float | None
    catchup_before: float | None
    catchup_marker: str | None
    failures: int = 0


def find(database: sqlite3.Connection, connection_id: str, product: str) -> Position | None:
    row = database.execute(
        "SELECT * FROM source_positions WHERE connection_id=? AND product=?",
        (connection_id, product),
    ).fetchone()
    return Position(*row) if row else None


def save(
    database: sqlite3.Connection,
    connection_id: str,
    product: str,
    marker: str | None,
    cursor: str | None,
    now: float,
    *,
    again_at: float,
    catchup: tuple[float, float, str] | None = None,
) -> None:
    database.execute(
        "INSERT INTO source_positions(connection_id,product,marker,cursor,next_at,"
        "last_observed_at,problem,catchup_after,catchup_before,catchup_marker,failures) "
        "VALUES(?,?,?,?,?,?,NULL,?,?,?,0) ON CONFLICT(connection_id,product) DO UPDATE SET "
        "marker=excluded.marker,cursor=excluded.cursor,next_at=excluded.next_at,"
        "last_observed_at=excluded.last_observed_at,problem=NULL,"
        "catchup_after=excluded.catchup_after,catchup_before=excluded.catchup_before,"
        "catchup_marker=excluded.catchup_marker,failures=0",
        (connection_id, product, marker, cursor, again_at, now, *(catchup or (None, None, None))),
    )


def problem(
    database: sqlite3.Connection, connection_id: str, product: str, words: str, now: float
) -> None:
    with transaction(database):
        row = database.execute(
            "SELECT problem, failures FROM source_positions WHERE connection_id=? AND product=?",
            (connection_id, product),
        ).fetchone()
        consecutive = (int(row[1]) + 1) if row and row[0] is not None else 1
        delay = _BACKOFF_SECONDS[min(consecutive - 1, len(_BACKOFF_SECONDS) - 1)]
        database.execute(
            "INSERT INTO source_positions(connection_id,product,next_at,problem,failures) "
            "VALUES(?,?,?,?,?) ON CONFLICT(connection_id,product) DO UPDATE "
            "SET problem=excluded.problem,next_at=excluded.next_at,failures=excluded.failures",
            (connection_id, product, now + delay, words[:1000], consecutive),
        )


def read_on(
    database: sqlite3.Connection, connection_id: str, product: str, problems: tuple[str, ...]
) -> None:
    """A read that moved on without finishing: any of `problems` left by an earlier read is
    cleared, the position and its next read kept as they are."""
    with transaction(database):
        database.execute(
            "UPDATE source_positions SET problem=NULL WHERE connection_id=? AND product=? "
            "AND problem IN (SELECT value FROM json_each(?))",
            (connection_id, product, json.dumps(problems)),
        )


def forget(
    database: sqlite3.Connection,
    connection_id: str,
    product: str,
    *,
    observed_at: float | None = None,
) -> None:
    """With `observed_at`, only the row as it was then: a newer one saved meanwhile stays."""
    with transaction(database):
        database.execute(
            "DELETE FROM source_positions WHERE connection_id=? AND product=? "
            "AND (? IS NULL OR last_observed_at=?)",
            (connection_id, product, observed_at, observed_at),
        )


def collector_key(collector: str) -> str:
    return "collector:" + collector


def collector_problem(
    database: sqlite3.Connection, connection_id: str, collector: str
) -> str | None:
    position = find(database, connection_id, collector_key(collector))
    return position.problem if position else None
