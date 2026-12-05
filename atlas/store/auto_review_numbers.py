"""Auto Review's numbers since a time (GLOSSARY: Auto Review)."""

import sqlite3
from dataclasses import dataclass

from atlas.store.auto_review_blocks import FLOOR_HELD


@dataclass(frozen=True)
class AutoReviewNumbers:
    checked: int
    allowed: int
    stopped: int
    then_allowed: int
    then_denied: int
    waiting: int


def since(database: sqlite3.Connection, start: float) -> AutoReviewNumbers:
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
