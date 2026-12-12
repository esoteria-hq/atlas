"""What users told Esoteria, kept in the Accounts store where the developer reads it
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md): what the
builder copies from each profile (Tell us, a guest's replies to Atlas's day 2 and day 6 asks), and
what a guest whose free week ended wrote on the Plan-ended page. Each is kept once by its key and
told to the Accounts Slack channel once (`untold`, `told`); a row outlives its Account, keeping
the email it came from.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

from atlas.user_feedback import FeedbackKind, Said

# The one key a guest's answer on the Plan-ended page is kept under in its Account.
WHY_NOT_KEY = "week-ended"


@dataclass(frozen=True)
class Kept:
    id: int
    email: str | None
    kind: FeedbackKind
    words: str
    said_at: float


class Feedback:
    """On the Accounts store's connection (`atlas.gateway.accounts`)."""

    def __init__(self, db: sqlite3.Connection, now: Callable[[], float]) -> None:
        self._db = db
        self._now = now

    def keep(self, account_id: str, said: Said) -> bool:
        """Keep what the Account's profile says its user said, once by its key; whether it is
        new."""
        cursor = self._db.execute(
            "INSERT INTO feedback (account, email, key, kind, words, said_at)"
            " SELECT id, email, ?, ?, ?, ? FROM accounts WHERE id = ?"
            " ON CONFLICT (account, key) DO NOTHING",
            (said.key, said.kind, said.words, said.said_at, account_id),
        )
        return cursor.rowcount > 0

    def why_not(self, account_id: str, words: str) -> bool:
        """What a guest whose week ended wrote on why they didn't pay, kept once per Account:
        an answer from a second tab, or sent at the same moment, is ignored. Whether it was
        kept."""
        return self.keep(account_id, Said(WHY_NOT_KEY, "week-ended", words, self._now()))

    def answered_why_not(self, account_id: str) -> bool:
        return (
            self._db.execute(
                "SELECT 1 FROM feedback WHERE account = ? AND kind = 'week-ended'", (account_id,)
            ).fetchone()
            is not None
        )

    def of(self, account_id: str) -> list[Kept]:
        rows = self._db.execute(
            "SELECT * FROM feedback WHERE account = ? ORDER BY said_at, id", (account_id,)
        ).fetchall()
        return [_kept(row) for row in rows]

    def untold(self) -> list[Kept]:
        rows = self._db.execute(
            "SELECT * FROM feedback WHERE told_at IS NULL ORDER BY said_at, id"
        ).fetchall()
        return [_kept(row) for row in rows]

    def told(self, kept: Kept) -> None:
        self._db.execute("UPDATE feedback SET told_at = ? WHERE id = ?", (self._now(), kept.id))


def _kept(row: sqlite3.Row) -> Kept:
    return Kept(row["id"], row["email"], row["kind"], row["words"], row["said_at"])
