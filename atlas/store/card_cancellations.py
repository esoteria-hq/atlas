"""Which approval cards the user's new message cancelled, kept apart from the words that tell the
model."""

import sqlite3


def record(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Cancelling it again keeps the later time."""
    database.execute(
        "INSERT INTO card_cancellations (card_id, cancelled_at) VALUES (?, ?)"
        " ON CONFLICT (card_id) DO UPDATE SET cancelled_at = excluded.cancelled_at",
        (card_id, now),
    )


def forget(database: sqlite3.Connection, card_id: str) -> None:
    database.execute("DELETE FROM card_cancellations WHERE card_id = ?", (card_id,))
