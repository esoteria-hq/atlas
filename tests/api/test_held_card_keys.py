"""A held card's keys as the engine names them (.scratch/card-parity/issues/04-chat-keys.md,
05-paused-by-your-rule.md): Allow once only beside Always allow, else Allow; and a card the
user's own Ask first rule paused offers no Always allow, refused if pressed anyway."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Any

import pytest

from atlas.api import held_actions
from atlas.api.card_views import cards_viewed
from atlas.approvals.approvals import CardRefused
from atlas.store import approvals, auto_review_blocks
from atlas.store.approvals import Card
from atlas.store.connections import save_connection
from atlas.store.db import connect
from atlas.store.sessions import create_session

ASK = "Ask me before adding to any shared note"


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        create_session(database, "session-1", source="chat", model="gpt-6-luna", now=0)
        yield database


def _note(database: sqlite3.Connection) -> Card:
    """A note addition on the user's Mac, held by its Needs approval level: clear of the floor,
    so Always allow may carry such additions out from then on."""
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id="mac-1",
        account="Maya's Mac",
        kind="notes.append",
        payload={
            "title": "Acme pilot",
            "folder": "Notes",
            "account": "iCloud",
            "text": "Pricing sent.",
        },
        summary="Add to Acme pilot",
        now=0,
    )


def _reviewed(database: sqlite3.Connection, rule: str | None) -> Card:
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account="Atlas",
        kind="auto_review.action",
        payload={
            "tool": "crm_change",
            "arguments": {"record": "companies/acme.md#Acme pilot", "stage": "Negotiation"},
            "reason": "Nobody asked for this.",
            "rule": rule,
            "review_failed": False,
        },
        summary="Move Acme pilot to Negotiation",
        now=0,
    )


def _paused(database: sqlite3.Connection, card: Card, verdict: dict[str, Any]) -> None:
    """`card` kept for the user by a block carrying `verdict`."""
    block = auto_review_blocks.record(
        database,
        session_id="session-1",
        task_id="task-1",
        tool="notes_append",
        arguments={},
        account=card.account,
        effect="changes",
        site=None,
        reason=f"Your Ask first rule “{ASK}” asks you first.",
        proposed_allow_rule=None,
        verdict=verdict,
        review_failed=False,
        review_id="review-1",
        run_id=None,
        now=0,
    )
    auto_review_blocks.carded(database, block.id, card.id)


def test_a_held_card_offering_always_allow_says_allow_once(database: sqlite3.Connection) -> None:
    [view] = cards_viewed(database, [_note(database)], now=0)

    assert (view.yes_word, view.no_word, view.always_allow) == ("Allow once", "Deny", True)


def test_an_auto_review_card_with_a_rule_to_save_says_allow_once(
    database: sqlite3.Connection,
) -> None:
    [view] = cards_viewed(database, [_reviewed(database, "Move deal stages in HubSpot")], now=0)

    assert (view.yes_word, view.always_allow) == ("Allow once", True)


def test_a_held_card_with_no_always_allow_says_allow(database: sqlite3.Connection) -> None:
    [view] = cards_viewed(database, [_reviewed(database, None)], now=0)

    assert (view.yes_word, view.always_allow) == ("Allow", False)


def test_a_card_the_users_ask_first_rule_paused_offers_no_always_allow(
    database: sqlite3.Connection,
) -> None:
    card = _note(database)
    _paused(database, card, {"decision": "BLOCK", "paused_by_rule": ASK})

    [view] = cards_viewed(database, [card], now=0)

    assert view.paused_by_rule == ASK
    assert (view.yes_word, view.always_allow) == ("Allow", False)
    with pytest.raises(CardRefused):
        held_actions.check_always(database, card)


def _crm_change(database: sqlite3.Connection) -> Card:
    """A CRM change in the user's connected HubSpot, held by its Needs approval level."""
    hubspot = save_connection(
        database, provider="hubspot", address="maya@acme.com", name="Maya", scopes=(), now=0
    )
    return approvals.create_card(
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


def test_a_card_a_block_kept_without_the_users_rule_still_offers_always_allow(
    database: sqlite3.Connection,
) -> None:
    card = _crm_change(database)
    _paused(database, card, {"decision": "BLOCK", "paused_by_rule": None})

    [view] = cards_viewed(database, [card], now=0)

    assert (view.yes_word, view.always_allow) == ("Allow once", True)
    held_actions.check_always(database, card)


def _held_by_review(database: sqlite3.Connection, tool: str, arguments: dict[str, Any]) -> Card:
    """An Auto Review card holding a call of `tool` with `arguments`."""
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-2",
        connection_id=None,
        account="Atlas",
        kind="auto_review.action",
        payload={
            "tool": tool,
            "arguments": arguments,
            "reason": "Nobody asked for this.",
            "rule": None,
            "review_failed": False,
        },
        summary="Change it",
        now=0,
    )


def test_an_auto_review_card_holding_an_undoable_change_says_no_risk(
    database: sqlite3.Connection,
) -> None:
    card = _held_by_review(database, "crm_change", {"stage": "Negotiation"})

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk is None


def test_an_auto_review_card_holding_a_delete_on_the_cloud_computer_says_no_risk(
    database: sqlite3.Connection,
) -> None:
    card = _held_by_review(database, "delete_file", {"path": "/workspace/old.csv"})

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk is None


def test_an_auto_review_card_holding_a_file_moved_to_the_trash_has_no_risk_line(
    database: sqlite3.Connection,
) -> None:
    """The Trash gives it back, so it isn't a change that can't be undone."""
    card = _held_by_review(
        database, "mac_file_change", {"action": "trash", "path": "~/Documents/Acme.pdf"}
    )

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk is None


def test_an_auto_review_card_holding_a_file_replaced_says_it_cant_be_undone(
    database: sqlite3.Connection,
) -> None:
    card = _held_by_review(
        database,
        "mac_file_change",
        {"action": "write", "path": "~/Documents/Acme.md", "replace": True},
    )

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk == "This can't be undone."


def test_an_auto_review_card_holding_a_raw_request_says_it_runs_exactly_that(
    database: sqlite3.Connection,
) -> None:
    card = _held_by_review(database, "google_api_call", {"method": "POST", "url": "/v1/x"})

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk == "This runs exactly this request in your account."


def test_a_card_asking_to_use_an_app_on_the_mac_has_no_risk_line(
    database: sqlite3.Connection,
) -> None:
    card = approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-3",
        connection_id=None,
        account="Your Mac",
        kind="mac_app.use",
        payload={
            "tool": "mac_app_click",
            "arguments": {"pid": 42},
            "app": "Numbers",
            "bundle_id": "com.apple.iWork.Numbers",
        },
        summary="Use Numbers",
        now=0,
    )

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk is None


def _share(database: sqlite3.Connection) -> Card:
    """Atlas's card to share a file it made with Dana: an access change, which the floor keeps."""
    return approvals.create_card(
        database,
        session_id="session-1",
        tool_call_id="call-4",
        connection_id=None,
        account="Atlas",
        kind="tool.action",
        payload={
            "tool": "file_share",
            "arguments": {
                "file_id": "f-1",
                "file_name": "Acme notes.docx",
                "people": ["dana@acme.com"],
            },
            "evidence": None,
            "device_id": None,
            "context": None,
        },
        summary="Share Acme notes.docx",
        now=0,
    )


def test_a_card_sharing_a_file_says_it_changes_who_can_see_the_users_files(
    database: sqlite3.Connection,
) -> None:
    [view] = cards_viewed(database, [_share(database)], now=0)

    assert view.risk == "This changes who can see your files"


def test_an_auto_review_card_holding_a_share_says_it_changes_who_can_see_the_users_files(
    database: sqlite3.Connection,
) -> None:
    card = _held_by_review(database, "file_share", {"file_id": "f-1", "people": ["dana@acme.com"]})

    [view] = cards_viewed(database, [card], now=0)

    assert view.risk == "This changes who can see your files"
