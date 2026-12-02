"""What a Canvas's live sources last held (`atlas.tools.canvas_sources`): each source's value by
Canvas and source id, with the declaration it was kept for, when it came and, after a read that
failed, why; and when the Canvas last read its connectors, so it reads them at most every few
seconds."""

import json
import sqlite3
from dataclasses import dataclass

# A value as JSON holds it (`atlas.tools.canvas_sources.Json`); the store doesn't read its shape.
type Json = object


@dataclass(frozen=True)
class Kept:
    value: Json
    as_of: float
    error: str | None
    # The source's declaration the value was kept for (`canvas_sources.declaration`).
    declared: str


def kept(database: sqlite3.Connection, canvas_id: str) -> dict[str, Kept]:
    rows = database.execute(
        "SELECT source_id,value,as_of,error,declared FROM canvas_source_values WHERE canvas_id=?",
        (canvas_id,),
    ).fetchall()
    return {row[0]: Kept(json.loads(row[1]), row[2], row[3], row[4]) for row in rows}


def put(
    database: sqlite3.Connection,
    canvas_id: str,
    source_id: str,
    value: Json,
    now: float,
    declared: str,
) -> None:
    """`value` is the source, as `declared`, at its newest, as of `now`."""
    database.execute(
        "INSERT INTO canvas_source_values(canvas_id,source_id,value,as_of,error,declared) "
        "VALUES(?,?,?,?,NULL,?) ON CONFLICT(canvas_id,source_id) DO UPDATE SET "
        "value=excluded.value,as_of=excluded.as_of,error=NULL,declared=excluded.declared",
        (canvas_id, source_id, json.dumps(value, ensure_ascii=False), now, declared),
    )


def failed(
    database: sqlite3.Connection,
    canvas_id: str,
    source_id: str,
    error: str,
    snapshot: Json,
    declared: str,
) -> None:
    """The source's read, as `declared`, failed: its last value for that declaration stays (its
    snapshot when it had none), with why."""
    database.execute(
        "INSERT INTO canvas_source_values(canvas_id,source_id,value,as_of,error,declared) "
        "VALUES(?,?,?,0,?,?) ON CONFLICT(canvas_id,source_id) DO UPDATE SET "
        "error=excluded.error,"
        "value=CASE WHEN declared=excluded.declared THEN value ELSE excluded.value END,"
        "as_of=CASE WHEN declared=excluded.declared THEN as_of ELSE 0 END,"
        "declared=excluded.declared",
        (canvas_id, source_id, json.dumps(snapshot, ensure_ascii=False), error, declared),
    )


def refreshed_at(database: sqlite3.Connection, canvas_id: str) -> float | None:
    row = database.execute(
        "SELECT at FROM canvas_refreshes WHERE canvas_id=?", (canvas_id,)
    ).fetchone()
    return row[0] if row else None


def mark_refreshed(database: sqlite3.Connection, canvas_id: str, now: float) -> None:
    database.execute(
        "INSERT INTO canvas_refreshes(canvas_id,at) VALUES(?,?) "
        "ON CONFLICT(canvas_id) DO UPDATE SET at=excluded.at",
        (canvas_id, now),
    )
