"""Which approval cards expired: a chat's card nobody answered in time, and how long it waited."""

import sqlite3


def record(database: sqlite3.Connection, card_id: str, *, now: float, waited: float | None) -> None:
    """Keep `card_id` as expired at `now`, after waiting `waited` seconds (None: not known);
    expiring again keeps the later time."""
    database.execute(
        "INSERT INTO card_expiries (card_id, expired_at, waited) VALUES (?, ?, ?)"
        " ON CONFLICT (card_id) DO UPDATE SET expired_at = excluded.expired_at,"
        " waited = excluded.waited",
        (card_id, now, waited),
    )


def forget(database: sqlite3.Connection, card_id: str) -> None:
    database.execute("DELETE FROM card_expiries WHERE card_id = ?", (card_id,))


def expired(database: sqlite3.Connection, card_id: str) -> bool:
    found = database.execute("SELECT 1 FROM card_expiries WHERE card_id = ?", (card_id,))
    return found.fetchone() is not None
