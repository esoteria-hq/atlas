"""What already waits about a conversation thread (an email or Slack thread) or the people on it,
whichever run made it."""

import json
import sqlite3
from collections.abc import Collection, Iterable
from datetime import UTC, datetime
from email.utils import getaddresses
from typing import cast
from zoneinfo import ZoneInfo

from atlas.store import approvals, open_items
from atlas.store.approvals import Card, JsonObject
from atlas.store.card_recipients import recipients
from atlas.store.card_threads import thread_of

WORDS_CHARS = 1_500


def about(
    database: sqlite3.Connection,
    *,
    connection_id: str | None,
    thread: str | None,
    people: Iterable[str],
    zone: ZoneInfo | None,
    besides: Collection[str] = (),
) -> JsonObject:
    """`waiting_cards` and `open_items` about the thread (`thread` in `connection_id`) or anyone
    in `people` (addresses, or whole headers holding them), each only when there are any; the
    cards in `besides` left out. Times are on the user's clock (`zone`, UTC while unknown)."""
    reached = {address.lower() for _, address in getaddresses(list(people)) if "@" in address}
    cards = [
        card
        for card in reversed(approvals.waiting_cards(database))
        if card.id not in besides
        and (
            _replies_on(card, connection_id, thread)
            or reached & {each.lower() for each in recipients(card.kind, card.payload)}
        )
    ]
    items = [
        item
        for item in open_items.open_now(database)
        if _cites(item, connection_id, thread) or _names(item, reached)
    ]
    facts: JsonObject = {}
    if cards:
        facts["waiting_cards"] = [card_facts(card, zone) for card in cards]
    if items:
        facts["open_items"] = [
            {
                "id": item.id,
                "text": item.text,
                "next": item.next,
                "waiting_on": item.waiting_on,
                "people": json.loads(item.people_json),
            }
            for item in items
        ]
    return facts


def card_facts(card: Card, zone: ZoneInfo | None) -> JsonObject:
    words = str(card.payload.get("body") or card.payload.get("text") or "")
    if len(words) > WORDS_CHARS:
        words = words[:WORDS_CHARS] + "… (the card holds the rest)"
    return {
        "approval_id": card.id,
        "kind": card.kind,
        "summary": card.summary,
        "proposed_at": datetime.fromtimestamp(card.created_at, zone or UTC).isoformat(
            timespec="minutes"
        ),
        "status": "waiting for the user's decision",
        "reaches": recipients(card.kind, card.payload, card.account),
        **({"thread_id": thread} if (thread := thread_of(card.kind, card.payload)) else {}),
        **({"words": words} if words else {}),
    }


def _replies_on(card: Card, connection_id: str | None, thread: str | None) -> bool:
    return (
        thread is not None
        and card.connection_id == connection_id
        and thread_of(card.kind, card.payload) == thread
    )


def _cites(item: open_items.Item, connection_id: str | None, thread: str | None) -> bool:
    if thread is None:
        return False
    sources = cast(list[object], json.loads(item.sources_json or "[]"))
    return any(
        source.get("resource") == thread
        and source.get("connection_id") in (connection_id, None, "")
        for source in (cast(JsonObject, each) for each in sources if isinstance(each, dict))
    )


def _names(item: open_items.Item, reached: set[str]) -> bool:
    if not reached:
        return False
    people = " ".join(str(each) for each in json.loads(item.people_json or "[]")).lower()
    return any(address in people for address in reached)
