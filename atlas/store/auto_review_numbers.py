"""Auto Review's numbers since a time (GLOSSARY: Auto Review; the ADR's "a bad reviewer shows up in
the numbers"): every review is recorded, an ALLOW in its run's Trace alone (an `auto_review` entry,
`harness.auto_review`) and a block or a failed review also in `auto_review_blocks`, with what the
user then did on the card it brought them (Allow once, Always allow or Send: allowed; Deny or
Dismiss: denied). So the actions checked are those let go plus those stopped, and a stopped one
neither decided nor waiting on its card is one Atlas went another way about. A call the floor kept
on its card (`FLOOR_HELD`) no reviewer saw, so it isn't counted."""

import sqlite3
from dataclasses import dataclass

from atlas.store.auto_review_blocks import FLOOR_HELD


@dataclass(frozen=True)
class AutoReviewNumbers:
    checked: int
    allowed: int
    # Blocked, or not reviewed at all (a failed review), each of which becomes a card if Atlas
    # still needs it.
    stopped: int
    then_allowed: int
    then_denied: int
    # Its card still waits for the user.
    waiting: int


def since(database: sqlite3.Connection, start: float) -> AutoReviewNumbers:
    """The reviews from `start` (Unix seconds) on."""
    (allowed,) = database.execute(
        "SELECT COUNT(*) FROM trace_tool_calls WHERE name = 'auto_review' AND started_at >= ?"
        " AND json_valid(output) AND json_extract(output, '$.decision') = 'ALLOW'",
        (start,),
    ).fetchone()
    stopped, then_allowed, then_denied, waiting = database.execute(
        "SELECT COUNT(*),"
        " COALESCE(SUM(b.decision IN ('allowed_once', 'always_allowed')), 0),"
        " COALESCE(SUM(b.decision = 'denied'), 0),"
        " COALESCE(SUM(b.decision IS NULL AND a.status = 'pending'), 0)"
        " FROM auto_review_blocks b LEFT JOIN approvals a ON a.id = b.card_id"
        " WHERE b.created_at >= ? AND json_extract(b.verdict, '$.decision') IS NOT ?",
        (start, FLOOR_HELD),
    ).fetchone()
    return AutoReviewNumbers(
        checked=allowed + stopped,
        allowed=allowed,
        stopped=stopped,
        then_allowed=then_allowed,
        then_denied=then_denied,
        waiting=waiting,
    )
