"""A held card the user decided with Always allow says what it kept from then on: on a card the
user's permission level held, that action's level, never a rule; an Auto Review card's "Added to
your Allow rules" is in the card outcome examples (`card_outcome_examples.json`)."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.api import held_actions
from atlas.api.card_views import card_viewed
from atlas.store import action_permissions, approvals, auto_review_rules, permission_levels
from atlas.store.approvals import Card
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import create_session


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        yield database


def _always_allowed(database: sqlite3.Connection, card: Card) -> Card:
    """`card` decided with Always allow, as the approval desk does, and gone through."""
    held_actions.always_allow(database, card, now=1)
    approvals.start_sending(database, card.id, card.payload, now=1, by="pressed")
    sent = approvals.finish(database, card.id, "sent")
    assert sent is not None
    return sent


def test_always_allow_on_a_card_its_level_held_says_the_level_changed_not_a_rule(
    database: sqlite3.Connection,
) -> None:
    hubspot = save_connection(
        database, provider="hubspot", address="maya@acme.com", name="Maya", scopes=(), now=0
    )
    card = approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=hubspot.id,
        account="HubSpot",
        kind="crm.change",
        payload={
            "crm": "HubSpot",
            "subject": "deal",
            "word": "deal",
            "crm_id": "18273645",
            "name": "Acme pilot",
            "old": {"stage": "Proposal"},
            "stage": "Negotiation",
            "stages": ["Proposal", "Negotiation"],
        },
        summary="Move Acme pilot to Negotiation",
        now=0,
    )
    action = action_permissions.action_of(card)
    assert action is not None

    shown = card_viewed(database, _always_allowed(database, card), now=2)

    assert shown.outcome is not None
    assert (shown.outcome.word, shown.outcome.detail) == (
        "Always allowed",
        "Set to Always allow in Connectors",
    )
    assert permission_levels.permission(database, hubspot.id, action).level == "always_allow"
    assert auto_review_rules.auto_review_rules(database).allow_automatically == ()
