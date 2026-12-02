"""When Atlas's own lookups are paused for this Profile (`atlas_lookup_pauses`): the supplier said
the key's record allowance is used up, so nothing is asked until the pause ends; and which Sales
quotes' lookups a pause stopped, for their receipts."""

import sqlite3

from atlas.store.db import transaction


def pause(database: sqlite3.Connection, quote_id: str, *, at: float, until: float) -> None:
    """The quote's lookup met a pause at `at` that lasts until `until`."""
    with transaction(database):
        database.execute(
            "INSERT INTO atlas_lookup_pauses (quote_id, at, until) VALUES (?, ?, ?)",
            (quote_id, at, until),
        )


def paused_until(database: sqlite3.Connection, now: float) -> float | None:
    """When the pause on now ends; None while lookups aren't paused."""
    row = database.execute(
        "SELECT MAX(until) FROM atlas_lookup_pauses WHERE at <= ? AND until > ?", (now, now)
    ).fetchone()
    return float(row[0]) if row[0] is not None else None


def stopped(database: sqlite3.Connection, quote_id: str) -> bool:
    """Whether a pause stopped one of the quote's lookups."""
    row = database.execute(
        "SELECT 1 FROM atlas_lookup_pauses WHERE quote_id = ? LIMIT 1", (quote_id,)
    ).fetchone()
    return row is not None
