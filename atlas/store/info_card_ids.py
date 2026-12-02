"""Info cards a tool registered in a chat under a short id, and the SendToUser call that showed
each: Grok Bot's render card registry (`render-card-registry.ts`,
~/code/grok-re/static/sand-host/x-ce1748b/sand-host/sand-eval-runner.cjs:586553), kept in the
store so the chat shows the cards again when it is reopened
(docs/adr/2026-11-07-info-cards-show-by-id.md). An id is five characters from 0-9A-Z, matched
without case, unique in its chat."""

import json
import secrets
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from atlas.store.db import transaction

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_LENGTH = 5

type Card = dict[str, Any]


@dataclass(frozen=True)
class Registered:
    """A card a tool registered: its id, the call whose result gave it, the card as the wire
    carries it, and the SendToUser call that showed it (None until one did)."""

    id: str
    call_id: str
    card: Card
    shown_by: str | None


def register(
    database: sqlite3.Connection, *, session_id: str, call_id: str, card: Card, now: float
) -> str:
    """Keep `card`, which the call `call_id` of the chat `session_id` found, under a new id."""
    while True:
        card_id = "".join(secrets.choice(_ALPHABET) for _ in range(_LENGTH))
        with transaction(database):
            added = database.execute(
                "INSERT OR IGNORE INTO info_card_ids(session_id,id,call_id,card,registered_at) "
                "VALUES(?,?,?,?,?)",
                (session_id, card_id, call_id, json.dumps(card, ensure_ascii=False), now),
            ).rowcount
        if added:
            return card_id


def find(database: sqlite3.Connection, session_id: str, card_id: str) -> Registered | None:
    """The card registered in the chat under `card_id`, in any case; None for an id it never
    gave."""
    row = database.execute(
        "SELECT id,call_id,card,shown_by FROM info_card_ids WHERE session_id=? AND id=?",
        (session_id, card_id.strip().upper()),
    ).fetchone()
    if row is None:
        return None
    return Registered(row[0], row[1], cast(Card, json.loads(row[2])), row[3])


def turns_since(database: sqlite3.Connection, session_id: str, call_id: str) -> int | None:
    """How many of the user's messages the chat holds after the message that made the call
    `call_id`: 0 on its own turn, and on that turn resumed by a Subagent's report; None when the
    chat no longer holds the call (an edit took it back)."""
    row = database.execute(
        "SELECT id FROM messages WHERE session_id=? AND role='assistant' AND summary=0 "
        "AND (active=1 OR compacted=1) AND EXISTS (SELECT 1 FROM json_each(messages.tool_calls) "
        "WHERE json_extract(value,'$.call_id')=?)",
        (session_id, call_id),
    ).fetchone()
    if row is None:
        return None
    (count,) = database.execute(
        "SELECT COUNT(*) FROM messages WHERE session_id=? AND role='user' AND summary=0 "
        "AND (active=1 OR compacted=1) AND id>?",
        (session_id, row[0]),
    ).fetchone()
    return int(count)


def show(database: sqlite3.Connection, session_id: str, ids: Sequence[str], call_id: str) -> None:
    """Record that the SendToUser call `call_id` showed the cards `ids`, in that order."""
    with transaction(database):
        for order, card_id in enumerate(ids):
            database.execute(
                "UPDATE info_card_ids SET shown_by=?, shown_order=? WHERE session_id=? AND id=?",
                (call_id, order, session_id, card_id.strip().upper()),
            )


def shown_by(database: sqlite3.Connection, session_id: str, call_id: str) -> list[Card]:
    """The cards the SendToUser call `call_id` showed, in the order it listed them."""
    return [
        cast(Card, json.loads(card))
        for (card,) in database.execute(
            "SELECT card FROM info_card_ids WHERE session_id=? AND shown_by=? ORDER BY shown_order",
            (session_id, call_id),
        )
    ]


def shown_in(database: sqlite3.Connection, session_id: str) -> dict[str, list[Card]]:
    """Every card shown in the chat, by the SendToUser call that showed it, in its order."""
    shown: dict[str, list[Card]] = {}
    for call_id, card in database.execute(
        "SELECT shown_by,card FROM info_card_ids WHERE session_id=? AND shown_by IS NOT NULL "
        "ORDER BY shown_by, shown_order",
        (session_id,),
    ):
        shown.setdefault(call_id, []).append(cast(Card, json.loads(card)))
    return shown
