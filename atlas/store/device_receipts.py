"""Device action receipts give context without guessing which native messages are echoes."""

import json
import sqlite3
import uuid
from typing import Any

from atlas.store.db import transaction


def known(
    database: sqlite3.Connection,
    device_id: str,
    connector: str,
    resource: str,
    fingerprint: str | None = None,
    vault_id: str | None = None,
) -> list[dict[str, Any]]:
    kind, field = (
        ("imessage.send", "chat_id") if connector == "imessage" else ("notes.append", "note_id")
    )
    received = [
        {
            "kind": row[0],
            "resource": resource,
            "fingerprint": row[1],
            "matches_current_content": bool(fingerprint and fingerprint == row[1]),
            "task_id": row[2],
            "sent_at": row[3],
        }
        for row in database.execute(
            "SELECT kind,fingerprint,task_id,happened_at FROM device_action_receipts "
            "WHERE device_id=? AND connector=? AND resource=? AND vault_id IS ? "
            "ORDER BY happened_at DESC LIMIT 10",
            (device_id, connector, resource, vault_id),
        )
    ]
    if connector not in {"imessage", "apple_notes"}:
        return received
    return received + [
        {
            "kind": kind,
            "resource": resource,
            "sent_to": row[0],
            "text": str(json.loads(row[1]).get("text", ""))[:2000],
            "sent_at": row[2],
        }
        for row in database.execute(
            "SELECT result_id,payload,decided_at FROM approvals WHERE connection_id=? "
            "AND kind=? AND status='sent' AND json_extract(payload,?)=? "
            "ORDER BY decided_at DESC LIMIT 10",
            (device_id, kind, "$." + field, resource),
        )
    ]


def record(
    database: sqlite3.Connection,
    device_id: str,
    connector: str,
    resource: str,
    kind: str,
    fingerprint: str | None,
    vault_id: str | None,
    tool_call_id: str,
    task_id: str | None,
    now: float,
) -> None:
    """Only a confirmed native success is recorded; timeouts never invent an edit."""
    with transaction(database):
        database.execute(
            "INSERT INTO device_action_receipts "
            "SELECT ?,id,?,?,?,?,?,?,?,? FROM devices WHERE id=?",
            (
                uuid.uuid4().hex,
                connector,
                resource,
                kind,
                fingerprint,
                vault_id,
                tool_call_id,
                task_id,
                now,
                device_id,
            ),
        )
        database.execute(
            "DELETE FROM device_action_receipts WHERE device_id=? AND id NOT IN "
            "(SELECT id FROM device_action_receipts WHERE device_id=? "
            "ORDER BY happened_at DESC,rowid DESC LIMIT 1000)",
            (device_id, device_id),
        )
