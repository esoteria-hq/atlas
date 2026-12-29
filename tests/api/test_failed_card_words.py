"""Known failures explain what Atlas is stopped on without making unknown outcomes definite."""

import sqlite3
from contextlib import closing

from atlas.api.card_views import card_viewed
from atlas.store import approvals, db
from tests.api.test_row_titles import draft


def fail(database: sqlite3.Connection, card: approvals.Card) -> approvals.Card:
    approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")
    failed = approvals.finish(database, card.id, "failed", problem="Provider refused the change.")
    assert failed is not None
    return failed


def test_unknown_and_pending_never_claim_that_nothing_was_sent() -> None:
    with closing(db.connect()) as database:
        card = draft(database, "Slack to #deals: Pilot")
        pending_shown = card_viewed(database, card, now=2)
        assert pending_shown.lifecycle.status == "pending"
        assert "stopped_on" not in pending_shown.lifecycle.model_dump()
        approvals.start_sending(database, card.id, card.payload, now=2, by="pressed")
        unknown = approvals.finish(database, card.id, "unknown", problem="The reply was lost.")
        assert unknown is not None
        shown = card_viewed(database, unknown, now=2)

    assert shown.lifecycle.status == "unknown"
    assert "stopped_on" not in shown.lifecycle.model_dump()
    assert shown.outcome and shown.outcome.state == "cant_tell"
    assert shown.outcome.why == "The reply was lost."
