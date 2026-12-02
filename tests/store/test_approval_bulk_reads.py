"""Bulk card reads retain requested ordering and return only existing cards."""

import sqlite3

from atlas.store import approvals, sessions


def test_bulk_cards_retain_order_and_omit_missing_ids(database: sqlite3.Connection) -> None:
    sessions.create_session(database, "drafts", source="job", model="gpt", now=1)
    cards = [
        approvals.create_card(
            database,
            session_id="drafts",
            tool_call_id=str(number),
            connection_id=None,
            account="user@example.com",
            kind="email.send",
            payload={"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hello"},
            summary="Pilot",
            now=1,
        )
        for number in range(3)
    ]

    found = approvals.find_cards(database, [cards[2].id, "missing", cards[0].id])

    assert [card.id for card in found] == [cards[2].id, cards[0].id]
    assert approvals.find_cards(database, []) == []
