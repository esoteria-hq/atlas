"""How an approved card's send ends, for every kind's way of carrying it out."""

from typing import Any

from atlas.connections.reach import Using
from atlas.store import approvals as cards
from atlas.store import returned_cards
from atlas.store.approvals import Card


def finish(card: Card, using: Using, status: Any, **outcome: Any) -> Card:
    """How `card`'s send ended; a failed one whose connection needs reconnecting waits for the
    user again instead."""
    if status == "failed" and (
        back := returned_cards.turn_back(using.database, card, now=using.clock().timestamp())
    ):
        return back
    finished = cards.finish(using.database, card.id, status, **outcome)
    return finished or cards.find_card(using.database, card.id) or card
