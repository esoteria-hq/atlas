"""Owned recipient/sequence slots retain effects independently of wording revisions."""

import json
import sqlite3
from typing import Any

from atlas.store.db import transaction


def reserve(
    database: sqlite3.Connection,
    campaign_id: str,
    email: str,
    step: str,
    person_id: str,
    operation_id: str,
    connection_id: str,
    *,
    now: float,
) -> None:
    """Reserve before dispatch; a style correction cannot resend an already owned slot."""
    with transaction(database):
        database.execute(
            "INSERT INTO campaign_messages VALUES (?,?,?,?,?,?,?)",
            (campaign_id, email.casefold(), step, person_id, operation_id, connection_id, now),
        )


def receipt(
    database: sqlite3.Connection, campaign_id: str, email: str, step: str
) -> dict[str, Any] | None:
    row = database.execute(
        "SELECT o.id,o.task_id,o.call_id,o.status,o.result_json "
        "FROM campaign_messages m JOIN campaign_operations o ON o.id=m.operation_id "
        "WHERE m.campaign_id=? AND m.email=? AND m.sequence_step_id=?",
        (campaign_id, email.casefold(), step),
    ).fetchone()
    return (
        {
            "operation_id": row[0],
            "task_id": row[1],
            "call_id": row[2],
            "status": row[3],
            "result": json.loads(row[4]) if row[4] else None,
            "reused": True,
        }
        if row
        else None
    )


def accepted(database: sqlite3.Connection, campaign_id: str) -> int:
    return database.execute(
        "SELECT count(*) FROM campaign_messages m "
        "JOIN campaign_operations o ON o.id=m.operation_id "
        "WHERE m.campaign_id=? AND o.status='completed' "
        "AND json_extract(o.result_json,'$.status')='sent' "
        "AND coalesce(json_extract(o.result_json,'$.result_id'),'')!=''",
        (campaign_id,),
    ).fetchone()[0]
