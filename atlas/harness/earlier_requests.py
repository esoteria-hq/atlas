"""Authenticated same-chat requests for resolving references in a new user direction."""

import json
import sqlite3
from typing import Any

from atlas.store import execution_cards, task_directions, tasks
from atlas.text_security import redact


def context(database: sqlite3.Connection, root: tasks.Task) -> dict[str, Any]:
    """Keep whole direction histories only; omitted requests cannot establish permission."""
    candidates = database.execute(
        "SELECT t.id FROM tasks t JOIN messages m ON m.id=t.message_id "
        "AND m.session_id=t.session_id WHERE t.session_id=? AND t.parent_id IS NULL "
        "AND t.message_id<? AND m.active=1 AND m.summary=0 AND m.role='user' "
        "ORDER BY t.message_id DESC LIMIT 64",
        (root.session_id, root.message_id),
    ).fetchall()
    result: dict[str, Any] = {"requests": [], "omitted_requests": 0}
    for (identity,) in candidates:
        previous = tasks.find(database, identity)
        if previous is None or execution_cards.origin(database, identity).origin != "user_request":
            continue
        directions = task_directions.user_directions(database, previous, began_with_theirs=True)
        record = {
            "task_id": identity,
            "directions": [
                {"text": redact(item.text), "given_at": item.created_at} for item in directions
            ],
        }
        if (
            len(result["requests"]) == 4
            or len(json.dumps(result)) + len(json.dumps(record)) > 12000
        ):
            result["omitted_requests"] += 1
        else:
            result["requests"].append(record)
    result["requests"].reverse()
    return result
