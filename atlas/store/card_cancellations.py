"""Which approval cards the user's new message cancelled (`api.chat_approvals.cancel_waiting`),
kept apart from the words that tell the model, so what became of a card (`card_outcomes`) reads
why it was dismissed, not how. Kept with the dismissal that cancelled it
(`api.approval_cards.ApprovalDesk.dismiss`) and forgotten when the card comes back
(`approvals.undismiss`)."""

import sqlite3


def record(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Keep `card_id` as cancelled by the user's new message at `now`; cancelling it again keeps
    the later time."""
    database.execute(
        "INSERT INTO card_cancellations (card_id, cancelled_at) VALUES (?, ?)"
        " ON CONFLICT (card_id) DO UPDATE SET cancelled_at = excluded.cancelled_at",
        (card_id, now),
    )


def forget(database: sqlite3.Connection, card_id: str) -> None:
    """`card_id` came back: it is no longer cancelled."""
    database.execute("DELETE FROM card_cancellations WHERE card_id = ?", (card_id,))
