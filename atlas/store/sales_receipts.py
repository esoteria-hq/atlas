"""Compare exact connected sales effects independently of display-name and account aliases."""

import json
import sqlite3
from typing import Any, cast

from atlas.store import task_directions, tasks
from atlas.store.approvals import Card, find_card
from atlas.store.connections import find_connection


def repeated(database: sqlite3.Connection, card: Card, task: tasks.Task) -> Card | None:
    """Return an existing receipt for the same target/effect under unchanged task authority."""
    granted = task_directions.rep_instructions(database, tasks.root(database, task))
    rows = database.execute(
        "SELECT card_id,authority FROM action_reviews WHERE task_id=? AND card_id<>?",
        (task.id, card.id),
    ).fetchall()
    signature = _effect(card)
    if signature is None:
        return None
    for identity, authority in rows:
        previous = find_card(database, identity)
        if previous and json.loads(authority) == granted and _effect(previous) == signature:
            return previous
    return None


def _effect(card: Card) -> tuple[str, object, str] | None:
    payload = card.payload
    if card.kind == "app.launch" or (
        card.kind == "credits.spend" and payload.get("work") == "app.action"
    ):
        call: dict[str, Any] = {
            "app": payload["app_id"],
            "action": payload["action"],
            "arguments": payload["arguments"],
        }
        target = card.connection_id
    elif card.kind == "tool.action" and payload.get("tool") in {
        "RunAppAction",
        "RunInstantlyMethod",
        "CreateInstantlyCampaign",
    }:
        arguments = dict(payload["arguments"])
        target = arguments.get("connection", arguments.get("workspace"))
        arguments.pop("app", None)
        call = {"tool": payload["tool"], "arguments": arguments}
    else:
        return None
    return card.kind, target, json.dumps(call, sort_keys=True)


def observed(
    database: sqlite3.Connection, card: Card, observed_at: str, *, full: bool = False
) -> dict[str, Any]:
    """Project the actual receipt and its source; an outcome never grants another effect."""
    if card.status != "sent":
        return {
            "error": card.problem or "The connected sales operation did not complete.",
            "receipt_id": card.id,
            **({"uncertain": True} if card.status == "unknown" else {}),
        }
    result: dict[str, Any] = {
        "receipt_id": card.id,
        "status": card.status,
        "message": (card.outcome or {}).get("said") or f"Completed: {card.summary}.",
        "outcome": card.outcome,
        "result_id": card.result_id,
        "result_link": card.result_link,
    }
    if isinstance(answer := (card.outcome or {}).get("answer"), str):
        try:
            decoded: object = json.loads(answer)
            if card.kind == "tool.action" and isinstance(decoded, dict):
                result.update(
                    {
                        key: value
                        for key, value in cast(dict[str, Any], decoded).items()
                        if key not in {"receipt_id", "status"}
                    }
                )
            else:
                result["response"] = decoded
        except ValueError:
            result["response_text"] = answer
    connection = find_connection(database, card.connection_id or "")
    if "source" not in result and card.connection_id:
        result["source"] = {
            "connection_id": card.connection_id,
            "account": card.account,
            "provider": connection.provider if connection else card.payload.get("app_id", ""),
            "action": card.payload.get("action") or card.kind,
            "observed_at": observed_at,
        }
    kept = database.execute(
        "SELECT s.answer FROM connector_result_sources s JOIN action_reviews r "
        "ON r.task_id=s.task_id JOIN approvals a ON a.id=r.card_id AND a.tool_call_id=s.call_id "
        "WHERE a.id=?",
        (card.id,),
    ).fetchone()
    if kept and (full or len(kept[0]) <= 30000):
        result["response"] = json.loads(kept[0])
    return result
