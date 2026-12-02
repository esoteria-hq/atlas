"""Read completed task-owned connector results for source-grounded Prospect list imports."""

import json
import sqlite3
from typing import Any, cast

from atlas.store.db import transaction


def recorded_call(
    database: sqlite3.Connection, task_id: str, call_id: str
) -> tuple[str, dict[str, Any], dict[str, Any]]:
    """Only a completed successful call in this task supplies import evidence."""
    row = database.execute(
        "SELECT name,arguments,output FROM task_steps "
        "WHERE task_id=? AND call_id=? AND status='completed'",
        (task_id, call_id),
    ).fetchone()
    if row is None or not row[2]:
        raise ValueError("Choose a completed connector call in this task.")
    result = json.loads(row[2])
    if not isinstance(result, dict):
        raise ValueError("The connector result must be an object.")
    result = cast(dict[str, Any], result)
    if "error" in result or result.get("uncertain"):
        raise ValueError("Failed or uncertain calls cannot establish prospect results.")
    full = database.execute(
        "SELECT answer FROM connector_result_sources WHERE task_id=? AND call_id=?",
        (task_id, call_id),
    ).fetchone()
    if full:
        result["response"] = json.loads(full[0])
    return row[0], json.loads(row[1]), result


def retain(
    database: sqlite3.Connection, task_id: str, call_id: str, answer: dict[str, Any]
) -> None:
    """Keep exact observed JSON apart from display truncation, never overwrite a call's evidence.

    Four million characters matches the existing saved-result bound. An oversized result stays
    visible as partial; it cannot supply a complete import and must not justify repeating a spend.
    """
    encoded = json.dumps(answer, ensure_ascii=False)
    if len(encoded) > 4_000_000:
        return
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO connector_result_sources VALUES (?,?,?)",
            (task_id, call_id, encoded),
        )


def retain_card(database: sqlite3.Connection, card_id: str, answer: dict[str, Any]) -> None:
    """Bind paid connector evidence through the server-created receipt's task and call."""
    owner = database.execute(
        "SELECT r.task_id,a.tool_call_id FROM action_reviews r "
        "JOIN approvals a ON a.id=r.card_id WHERE r.card_id=?",
        (card_id,),
    ).fetchone()
    if owner:
        retain(database, owner[0], owner[1], answer)
