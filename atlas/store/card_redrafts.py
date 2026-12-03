"""The card a newer reply card replaced, as it stood: what the newer one changed in this revision
(the card's "Changed in this revision"), when Atlas redrafted a reply still waiting
(`api/one_reply.py`)."""

import json
import sqlite3

from atlas.store.approvals import JsonObject
from atlas.store.db import transaction


def record(database: sqlite3.Connection, card_id: str, redrafted_from: JsonObject) -> None:
    """Card `card_id` was drafted in place of a card whose payload was `redrafted_from`."""
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO card_redrafts (card_id, redrafted_from) VALUES (?, ?)",
            (card_id, json.dumps(redrafted_from, ensure_ascii=False)),
        )


def redrafted_from(database: sqlite3.Connection, card_ids: list[str]) -> dict[str, JsonObject]:
    """The payload each of `card_ids` was drafted in place of, for those drafted in place of
    one."""
    if not card_ids:
        return {}
    marks = ",".join("?" * len(card_ids))
    rows = database.execute(
        f"SELECT card_id, redrafted_from FROM card_redrafts WHERE card_id IN ({marks})", card_ids
    ).fetchall()
    return {card_id: json.loads(payload) for card_id, payload in rows}
