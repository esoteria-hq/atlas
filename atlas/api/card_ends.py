"""When a waiting card leaves Needs you, as the card says it: only a real time, never the end of
the working day every card has."""

import sqlite3

from atlas.api.contracts.approvals import CardEnd
from atlas.store import card_expiry


def of(database: sqlite3.Connection, task_id: str) -> CardEnd | None:
    """The end the card of `task_id`'s work says; None when only the default window ends it."""
    expiry = card_expiry.of(database, task_id)
    if expiry is None or expiry.why in {card_expiry.DAY_END, card_expiry.APPROVAL_WINDOW}:
        return None
    by = "deadline" if expiry.why == card_expiry.DEADLINE else "own"
    return CardEnd(at=expiry.at, why=expiry.why, by=by)
