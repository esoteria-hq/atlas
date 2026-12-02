"""Durable connector write intents and confirmed receipts; unresolved intents are never replayed."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from atlas.store.db import transaction


@dataclass(frozen=True)
class Intent:
    resource_id: str
    result: dict[str, Any] | None
    new: bool


def begin(
    database: sqlite3.Connection,
    connection: str,
    request_id: str,
    operation: str,
    payload: dict[str, Any],
    resource_id: str = "",
) -> Intent:
    encoded = json.dumps(payload, sort_keys=True)
    with transaction(database):
        row = database.execute(
            "SELECT operation,payload,resource_id,result FROM connector_write_intents "
            "WHERE connection_id=? AND request_id=?",
            (connection, request_id),
        ).fetchone()
        if row:
            if row[0] != operation or row[1] != encoded:
                raise ValueError(
                    "That request_id already names a different change. Use its original arguments."
                )
            return Intent(row[2], json.loads(row[3]) if row[3] else None, False)
        unresolved = database.execute(
            "SELECT resource_id FROM connector_write_intents WHERE connection_id=? "
            "AND operation=? AND payload=? AND result IS NULL",
            (connection, operation, encoded),
        ).fetchone()
        if unresolved:
            raise ValueError(
                "An identical change is unconfirmed. "
                "Reconcile its original request_id before retrying."
            )
        identifier = resource_id or str(uuid4())
        database.execute(
            "INSERT INTO connector_write_intents VALUES (?,?,?,?,?,NULL)",
            (connection, request_id, operation, encoded, identifier),
        )
    return Intent(identifier, None, True)


def confirm(
    database: sqlite3.Connection, connection: str, request_id: str, result: dict[str, Any]
) -> None:
    with transaction(database):
        database.execute(
            "UPDATE connector_write_intents SET result=? WHERE connection_id=? AND request_id=?",
            (json.dumps(result), connection, request_id),
        )


def refused(database: sqlite3.Connection, connection: str, request_id: str) -> None:
    """Forget only a definitely refused attempt; unknown outcomes retain their original intent."""
    with transaction(database):
        database.execute(
            "DELETE FROM connector_write_intents WHERE connection_id=? AND request_id=? "
            "AND result IS NULL",
            (connection, request_id),
        )
