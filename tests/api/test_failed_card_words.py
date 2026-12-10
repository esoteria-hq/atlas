"""Known failures explain what Atlas is stopped on without making unknown outcomes definite."""

import sqlite3
from contextlib import closing

import pytest

from atlas.api.card_views import card_viewed
from atlas.card_kinds import CardKind
from atlas.store import approvals, connections, db
from tests.api.test_row_titles import draft


@pytest.mark.parametrize(
    ("kind", "payload", "expected"),
    [
        (
            "email.send",
            {"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hello"},
            "This email didn't go, and nothing was sent.",
        ),
        ("slack.send", None, "This Slack message didn't go, and nothing was posted."),
        (
            "imessage.send",
            {"conversation": "Priya", "people": ["Priya"], "group": False, "text": "Hello"},
            "This text didn't go, and nothing was sent.",
        ),
        (
            "calendar.change",
            {
                "action": "create",
                "calendar_id": "primary",
                "title": "Pilot",
                "start": "2026-11-15T12:00:00Z",
                "end": "2026-11-15T13:00:00Z",
                "attendees": [],
                "location": "",
                "description": "",
                "notify": True,
                "zone": "UTC",
            },
            "This calendar change didn't go through, and nothing changed.",
        ),
        (
            "notes.append",
            {"title": "Pilot", "folder": "Work", "account": "user", "text": "Hello"},
            "This didn't go through, and nothing changed.",
        ),
    ],
)
def test_known_failure_has_the_exact_sentence_on_the_card_and_opened_outcome(
    kind: CardKind,
    payload: approvals.JsonObject | None,
    expected: str,
) -> None:
    with closing(db.connect()) as database:
        card = draft(database, "A failed action", kind=kind, payload=payload)
        failed = fail(database, card)
        shown = card_viewed(database, failed, now=2)

    assert shown.lifecycle.status == "failed"
    assert shown.lifecycle.stopped_on == expected
    assert shown.outcome and shown.outcome.why == expected
    assert shown.lifecycle.problem == "Provider refused the change."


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


@pytest.mark.parametrize(
    ("provider", "same_id", "lost", "expected"),
    [
        ("slack", True, True, "Atlas can't post in #deals until Slack is back."),
        ("slack", False, True, "This Slack message didn't go, and nothing was posted."),
        ("google", True, True, "This Slack message didn't go, and nothing was posted."),
        ("slack", True, False, "This Slack message didn't go, and nothing was posted."),
    ],
)
def test_reconnect_failure_words_match_connection_id_and_provider(
    provider: str,
    same_id: bool,
    lost: bool,
    expected: str,
) -> None:
    with closing(db.connect()) as database:
        account = connections.save_connection(
            database,
            provider=provider,
            address="user@example.com",
            name="Northwind",
            scopes=(),
            now=1,
        )
        if lost:
            connections.mark_needs_reconnect(database, account, "Sign in again.")
        card = draft(database, "Slack to #deals: Pilot")
        if same_id:
            database.execute(
                "UPDATE approvals SET connection_id=? WHERE id=?", (account.id, card.id)
            )
            card = approvals.find_card(database, card.id)
            assert card is not None
        shown = card_viewed(database, fail(database, card), now=2)

    assert shown.lifecycle.status == "failed"
    assert shown.lifecycle.stopped_on == expected
    assert shown.outcome and shown.outcome.why == expected


@pytest.mark.parametrize(
    ("kind", "provider", "payload", "expected"),
    [
        ("slack.send", "google", None, "This Slack message didn't go, and nothing was posted."),
        (
            "crm.change",
            "salesforce",
            {
                "crm": "HubSpot",
                "subject": "deal",
                "word": "deal",
                "crm_id": "pilot",
                "name": "Acme pilot",
                "old": {},
            },
            "This didn't go through, and nothing changed.",
        ),
    ],
)
def test_incidental_app_hint_cannot_broaden_a_declared_kind_provider(
    kind: CardKind,
    provider: str,
    payload: approvals.JsonObject | None,
    expected: str,
) -> None:
    with closing(db.connect()) as database:
        account = connections.save_connection(
            database,
            provider=provider,
            address="user@example.com",
            name="User",
            scopes=(),
            now=1,
        )
        connections.mark_needs_reconnect(database, account, "Sign in again.")
        card = draft(database, "Pilot update", kind=kind, payload=payload)
        changed = approvals.change_waiting(
            database, card.id, {**card.payload, "app": connections.PROVIDER_NAMES[provider]}
        )
        assert changed is not None
        database.execute(
            "UPDATE approvals SET connection_id=? WHERE id=?",
            (account.id, card.id),
        )
        shown = card_viewed(database, fail(database, changed), now=2)

    assert shown.lifecycle.status == "failed"
    assert shown.lifecycle.stopped_on == expected
