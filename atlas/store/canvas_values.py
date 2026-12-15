"""What a Canvas's live sources last held: each source's value by Canvas and source id."""

import json
import sqlite3
from dataclasses import dataclass

type Json = object


@dataclass(frozen=True)
class Kept:
    value: Json
    as_of: float
    error: str | None
    declared: str
    routine_id: str | None = None
    task_id: str | None = None


def kept(database: sqlite3.Connection, canvas_id: str) -> dict[str, Kept]:
    rows = database.execute(
        "SELECT source_id,value,as_of,error,declared,routine_id,task_id "
        "FROM canvas_source_values WHERE canvas_id=?",
        (canvas_id,),
    ).fetchall()
    return {
        row[0]: Kept(json.loads(row[1]), row[2], row[3], row[4], row[5], row[6]) for row in rows
    }


def put(
    database: sqlite3.Connection,
    canvas_id: str,
    source_id: str,
    value: Json,
    now: float,
    declared: str,
    routine_id: str | None = None,
    task_id: str | None = None,
) -> None:
    database.execute(
        "INSERT INTO canvas_source_values"
        "(canvas_id,source_id,value,as_of,error,declared,routine_id,task_id) "
        "VALUES(?,?,?,?,NULL,?,?,?) ON CONFLICT(canvas_id,source_id) DO UPDATE SET "
        "value=excluded.value,as_of=excluded.as_of,error=NULL,declared=excluded.declared,"
        "routine_id=excluded.routine_id,task_id=excluded.task_id",
        (
            canvas_id,
            source_id,
            json.dumps(value, ensure_ascii=False),
            now,
            declared,
            routine_id,
            task_id,
        ),
    )


def failed(
    database: sqlite3.Connection,
    canvas_id: str,
    source_id: str,
    error: str,
    snapshot: Json,
    declared: str,
) -> None:
    """Its last value for that declaration stays (its snapshot when it had none), with why."""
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


def approved_digest(database: sqlite3.Connection, canvas_id: str) -> str | None:
    """The digest of live connector sources the user last approved for `canvas_id`."""
    row = database.execute(
        "SELECT sources_digest FROM canvas_live_consents WHERE canvas_id=?",
        (canvas_id,),
    ).fetchone()
    return str(row[0]) if row else None


def record_consent(database: sqlite3.Connection, canvas_id: str, digest: str, now: float) -> None:
    """Record the user's consent for `canvas_id` to read live sources matching `digest`."""
    database.execute(
        "INSERT INTO canvas_live_consents(canvas_id,sources_digest,approved_at) VALUES(?,?,?) "
        "ON CONFLICT(canvas_id) DO UPDATE SET "
        "sources_digest=excluded.sources_digest,approved_at=excluded.approved_at",
        (canvas_id, digest, now),
    )
