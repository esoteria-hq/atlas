"""When a waiting card leaves Needs you, as the card says it: only a real time, the moment its
work set or its Open item's deadline (`card_expiry`), never the end of the working day every card
has (V62; Grok Bot shows time left only on an offer with a real limit)."""

import sqlite3

from atlas.api.contracts.approvals import CardEnd
from atlas.store import card_expiry


def of(database: sqlite3.Connection, task_id: str) -> CardEnd | None:
    """The end the card of `task_id`'s work says; None when only the working day ends it."""
    expiry = card_expiry.of(database, task_id)
    if expiry is None or expiry.why == card_expiry.DAY_END:
        return None
    by = "deadline" if expiry.why == card_expiry.DEADLINE else "own"
    return CardEnd(at=expiry.at, why=expiry.why, by=by)
