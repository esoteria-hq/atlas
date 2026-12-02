"""Which approval cards expired: a chat's card nobody answered in time
(`api.chat_approvals.expire`), and how long it waited, kept apart from the words it tells the
model, so what an expired card offers (Always allow next time, `api.expired_cards`) and what
became of it (`card_outcomes`) read why it was dismissed, not how. Kept with the dismissal that
expired it (`api.approval_cards.ApprovalDesk.dismiss`) and forgotten when the card comes back
(`approvals.undismiss`)."""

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
    """`card_id` came back: it is no longer expired."""
    database.execute("DELETE FROM card_expiries WHERE card_id = ?", (card_id,))


def expired(database: sqlite3.Connection, card_id: str) -> bool:
    """Whether `card_id` was dismissed because nobody answered it in time."""
    found = database.execute("SELECT 1 FROM card_expiries WHERE card_id = ?", (card_id,))
    return found.fetchone() is not None
