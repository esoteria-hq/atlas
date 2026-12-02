"""Seen (GLOSSARY): when each card first came on screen in a focused window on Needs you, Home
or a chat (where a Comeback's cards live), as the desktop reports it (`card.seen`). A card is
keyed as `card_dismissals` keys it: an Atlas card by its task id, an approval card by its card id.
Only the first time is kept, so a report sent again changes nothing. The Cards log reads it
(`cards_log`); nothing else does."""

import sqlite3
from collections.abc import Iterable
from typing import Literal

from atlas.store.db import transaction

type SeenCardKind = Literal["atlas", "approval"]
type SeenCard = tuple[str, SeenCardKind]

# A mark outlives every card the Cards log can still read (Atlas's own finished work goes after 30
# days, `finished_work.KEEP_DAYS`), then goes.
KEEP_SECONDS = 60 * 24 * 3600.0


def mark(database: sqlite3.Connection, cards: Iterable[SeenCard], *, now: float) -> None:
    """Each of `cards` was on screen at `now`; one seen before keeps its first time."""
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO card_seen (card_id, card, seen_at) VALUES (?, ?, ?)",
            [(card_id, card, now) for card_id, card in set(cards)],
        )
        database.execute("DELETE FROM card_seen WHERE seen_at < ?", (now - KEEP_SECONDS,))


def first_seen(database: sqlite3.Connection, cards: Iterable[SeenCard]) -> dict[SeenCard, float]:
    """When each of `cards` that was seen first came on screen, by card."""
    wanted = set(cards)
    if not wanted:
        return {}
    found: dict[SeenCard, float] = {}
    for card_id, card, seen_at in database.execute("SELECT card_id, card, seen_at FROM card_seen"):
        key: SeenCard = (str(card_id), "atlas" if card == "atlas" else "approval")
        if key in wanted:
            found[key] = float(seen_at)
    return found
