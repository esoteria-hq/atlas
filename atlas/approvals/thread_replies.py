"""One reply card waits per conversation thread (an email thread, a Slack thread) in each account:
which waiting cards a newer reply on the same thread meets (by `store.card_threads`), which of
them are the user's (changed, or open in their editor), and the words a replaced one keeps.
The desk withdraws or keeps them (`api/one_reply.py`)."""

import sqlite3

from atlas.approvals.editing_holds import EditingHolds
from atlas.store import approvals as cards
from atlas.store.approvals import Card
from atlas.store.card_threads import thread_of

REPLACED = "Replaced by a newer reply Atlas drafted on the same thread."


def waiting_on_its_thread(database: sqlite3.Connection, card: Card) -> list[Card]:
    """The other cards still waiting for the user that reply on `card`'s thread in its account,
    oldest first; none when `card` isn't a reply."""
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
    """Whether the waiting card is the user's, which a newer draft must never throw away: it
    shows their own change (reworded at their word), or it is open in their editor now, where
    what they type lives only in the app until they press its key."""
    return (
        card.proposed_payload is not None or card.revised_from is not None or editing.held(card.id)
    )
