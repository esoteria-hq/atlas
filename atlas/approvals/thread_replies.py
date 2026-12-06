"""One reply card waits per conversation thread (an email thread, a Slack thread) in each
account."""

import sqlite3

from atlas.approvals.editing_holds import EditingHolds
from atlas.store import approvals as cards
from atlas.store.approvals import Card
from atlas.store.card_threads import thread_of

REPLACED = "Replaced by a newer reply Atlas drafted on the same thread."


def waiting_on_its_thread(database: sqlite3.Connection, card: Card) -> list[Card]:
    """Oldest first; empty when `card` isn't a reply."""
    thread = thread_of(card.kind, card.payload)
    if thread is None or card.connection_id is None:
        return []
    return [
        other
        for other in reversed(cards.waiting_cards(database))
        if other.id != card.id
        and other.kind == card.kind
        and other.connection_id == card.connection_id
        and thread_of(other.kind, other.payload) == thread
    ]


def theirs(card: Card, editing: EditingHolds) -> bool:
    """Whether the waiting card is the user's (changed by them, or open in their editor now),
    which a newer draft must never throw away."""
    return (
        card.proposed_payload is not None or card.revised_from is not None or editing.held(card.id)
    )
