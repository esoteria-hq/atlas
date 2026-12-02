"""The authoritative raw approval cohort shown on Needs you, independent of the read, and where
every other waiting card is instead (`places`)."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.store import approval_attention, failed_cards, review_visibility, sessions
from atlas.store.approvals import Card, waiting_cards

# Where a waiting card is: hidden by review visibility (shown nowhere), set aside with Not now,
# in the chat that proposed it (a chat's cards stay in that chat), else on Needs you.
type Place = Literal["hidden", "set aside", "chat", "needs you"]


@dataclass(frozen=True)
class CardScope:
    cards: tuple[Card, ...]
    needs_you: frozenset[str]


def places(database: sqlite3.Connection, cards: Sequence[Card]) -> dict[str, Place]:
    """Where each of `cards` is, by its id: Needs you shows only those placed "needs you"."""
    ids = [card.id for card in cards]
    hidden = review_visibility.hidden_cards(database, ids)
    aside = approval_attention.until(database, ids)
    chats = sessions.in_chats(database, sorted({card.session_id for card in cards}))
    return {
        card.id: "hidden"
        if card.id in hidden
        else "set aside"
        if card.id in aside
        else "chat"
        if card.session_id in chats
        else "needs you"
        for card in cards
    }


def scope(database: sqlite3.Connection, requested: Sequence[Card]) -> CardScope:
    """Union requested cards with pending and undismissed failures; visibility defines twins."""
    candidates = [*waiting_cards(database), *failed_cards.waiting(database)]
    placed = places(database, candidates)
    needs_you = frozenset(identity for identity, place in placed.items() if place == "needs you")
    combined = {card.id: card for card in candidates if card.id in needs_you}
    combined.update({card.id: card for card in requested})
    return CardScope(tuple(combined.values()), needs_you)
