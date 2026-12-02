"""Complete Profile-local data answers; bounded reads never contact or charge a supplier."""

import json
import secrets
import sqlite3
from typing import Any

from atlas.store.db import transaction


def save(
    database: sqlite3.Connection,
    *,
    session_id: str,
    tool: str,
    arguments: dict[str, Any],
    result: object,
    now: float,
) -> str:
    identity = "data_" + secrets.token_hex(12)
    with transaction(database):
        database.execute(
            "INSERT INTO atlas_data_results"
            " (id,session_id,tool,arguments_json,result_json,created_at) VALUES (?,?,?,?,?,?)",
            (
                identity,
                session_id,
                tool,
                json.dumps(arguments),
                json.dumps(result, ensure_ascii=False),
                now,
            ),
        )
    return identity


def read(database: sqlite3.Connection, identity: str, *, start: int, limit: int) -> dict[str, Any]:
    """A character page of a complete JSON answer, with provenance and the next offset."""
    row = database.execute(
        "SELECT tool,arguments_json,result_json,created_at FROM atlas_data_results WHERE id=?",
        (identity,),
    ).fetchone()
    if row is None:
        raise ValueError("No retained Atlas data result has that id.")
    tool, args, content, at = row
    end = min(len(content), start + limit)
    return {
        "result_id": identity,
        "tool": tool,
        "arguments": json.loads(args),
        "created_at": at,
        "content": content[start:end],
        "total_characters": len(content),
        "next_start": end if end < len(content) else None,
    }
