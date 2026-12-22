"""Needs you rows have short engine titles and distinguish visible twins on every read."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

import pytest

from atlas.api.card_lists import cards_waiting
from atlas.api.card_views import card_viewed
from atlas.card_kinds import CardKind
from atlas.store import approval_attention, approvals, db, sessions


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(db.connect()) as database:
        yield database


def draft(
    database: sqlite3.Connection,
    summary: str,
    *,
    kind: CardKind = "slack.send",
    payload: approvals.JsonObject | None = None,
    source: sessions.Source = "job",
) -> approvals.Card:
    session = summary + str(len(approvals.waiting_cards(database)))
    sessions.create_session(database, session, source=source, model="gpt", now=1)
    return approvals.create_card(
        database,
        session_id=session,
        tool_call_id="draft",
        connection_id="slack",
        account="user@example.com",
        kind=kind,
        payload=payload
        or {
            "destination": {
                "kind": "channel",
                "label": "#deals",
                "channel_id": "CDEALS",
                "shared": False,
                "members": 3,
            },
            "text": "A useful update.",
            "workspace": "Northwind",
            "workspace_address": "northwind.slack.com",
        },
        summary=summary,
        now=1,
    )


def test_visible_slack_twins_have_the_pinned_titles_even_in_singleton_reads(
    database: sqlite3.Connection,
) -> None:
    acme = draft(database, "Slack to #deals: Acme pilot update")
    globex = draft(database, "Slack to #deals: Globex renewal note")

    listed = {card.id: card for card in cards_waiting(database, now=2)}

    assert listed[acme.id].row_title == "Post in #deals: Acme pilot update"
    assert listed[globex.id].row_title == "Post in #deals: Globex renewal note"
    assert card_viewed(database, acme, now=2).row_title == listed[acme.id].row_title
    assert card_viewed(database, globex, now=2).row_title == listed[globex.id].row_title


def test_set_aside_and_chat_cards_do_not_rename_the_visible_card(
    database: sqlite3.Connection,
) -> None:
    visible = draft(database, "Slack to #deals: Acme pilot update")
    aside = draft(database, "Slack to #deals: Globex renewal note")
    draft(database, "Slack to #deals: Priya says hello", source="chat")
    approval_attention.set_aside(database, aside.id, 100)

    assert card_viewed(database, visible, now=2).row_title == "Post in #deals"


def test_unresolved_twins_have_distinct_details_for_sighted_users(
    database: sqlite3.Connection,
) -> None:
    first = draft(database, "Slack to #deals: Same message")
    second = draft(database, "Slack to #deals: Same message")

    a, b = card_viewed(database, first, now=2), card_viewed(database, second, now=2)

    assert a.row_title == b.row_title == "Post in #deals"
    assert a.row_detail and b.row_detail
    assert a.row_detail != b.row_detail


@pytest.mark.parametrize(
    ("kind", "payload", "summary", "expected"),
    [
        (
            "calendar.change",
            {
                "action": "create",
                "calendar_id": "primary",
                "title": "Acme pilot kickoff",
                "start": "2026-11-15T12:00:00Z",
                "end": "2026-11-15T13:00:00Z",
                "attendees": ["Priya Shah", "Dana", "Elena"],
                "location": "",
                "description": "",
                "notify": True,
                "zone": "UTC",
            },
            "Invite people to the pilot",
            "Invite Priya Shah and 2 others to Acme pilot kickoff",
        ),
        (
            "crm.change",
            {
                "crm": "HubSpot",
                "subject": "deal",
                "word": "deal",
                "crm_id": "acme",
                "name": "Acme pilot",
                "fields": [],
                "old": {},
            },
            "Update Acme pilot",
            "Update Acme pilot in HubSpot",
        ),
        (
            "imessage.send",
            {
                "conversation": "Priya Shah, Dana, Elena",
                "people": ["Priya Shah", "Dana", "Elena"],
                "group": True,
                "text": "Hello",
            },
            "Text the group",
            "Text the group with Priya Shah and 2 others",
        ),
    ],
)
def test_row_title_uses_the_action_and_the_specified_cut(
    database: sqlite3.Connection,
    kind: CardKind,
    payload: approvals.JsonObject,
    summary: str,
    expected: str,
) -> None:
    card = draft(database, summary, kind=kind, payload=payload)

    shown = card_viewed(database, card, now=2)

    assert shown.row_title == expected
    assert len(shown.row_title) <= 90
    assert len(shown.row_title.split(" ")) <= 14


def test_unresolved_twins_with_distinct_summaries_do_not_repeat_message_bodies(
    database: sqlite3.Connection,
) -> None:
    same = "Same beginning, going on for more words than any one title has room to hold"
    a = draft(database, f"Slack to #deals: {same}, in Acme")
    b = draft(database, f"Slack to #deals: {same}, in Globex")

    for card in (a, b):
        detail = card_viewed(database, card, now=2).row_detail
        assert detail and card.summary in detail
        assert "A useful update." not in detail


def test_a_kind_without_a_plain_action_uses_its_authored_heading_before_summary(
    database: sqlite3.Connection,
) -> None:
    card = draft(
        database,
        "The longer summary of this website action",
        kind="browser.send",
        payload={"url": "https://example.com", "title": "Pilot", "button": "Submit", "fields": []},
    )
    approvals.set_heading(database, card.id, "Send Acme pilot update")
    card = approvals.find_card(database, card.id)
    assert card is not None

    assert card_viewed(database, card, now=2).row_title == "Send Acme pilot update"


def test_suffix_title_collision_with_authored_base_gets_distinct_visible_detail(
    database: sqlite3.Connection,
) -> None:
    draft(database, "Slack to #deals: Acme pilot update")
    draft(database, "Slack to #deals: Globex renewal note")
    browser = draft(
        database,
        "Send the website update",
        kind="browser.send",
        payload={"url": "https://example.com", "title": "Pilot", "button": "Submit", "fields": []},
    )
    approvals.set_heading(database, browser.id, "Post in #deals: Acme pilot update")

    shown = cards_waiting(database, now=2)
    visible = [(card.row_title, card.row_detail) for card in shown]

    assert len(set(visible)) == len(visible)
    same_title = [card for card in shown if card.row_title == "Post in #deals: Acme pilot update"]
    assert len(same_title) == 2
    assert {card.row_detail[:7] for card in same_title if card.row_detail} == {"Item 1 ", "Item 2 "}
    unique_title = [
        card for card in shown if card.row_title == "Post in #deals: Globex renewal note"
    ]
    assert len(unique_title) == 1 and unique_title[0].row_detail is None
    assert all(len(card.row_title) <= 60 and len(card.row_title.split()) <= 6 for card in shown)
    assert visible == [(card.row_title, card.row_detail) for card in cards_waiting(database, now=2)]


def test_generated_detail_cannot_collide_with_literal_summary(
    database: sqlite3.Connection,
) -> None:
    payload: approvals.JsonObject = {
        "destination": {
            "kind": "channel",
            "label": "#deals",
            "channel_id": "CDEALS",
            "shared": False,
            "members": 3,
        },
        "text": "Update",
        "workspace": "Northwind",
        "workspace_address": "northwind.slack.com",
    }
    draft(database, "Slack to #deals: Same", payload=payload)
    draft(database, "Slack to #deals: Same", payload=payload)
    for literal in ("1 of 2", "Item 1"):
        draft(
            database,
            f"Slack to #deals: Same · Update · {literal}",
            payload={**payload, "text": "Different"},
        )

    shown = cards_waiting(database, now=2)
    visible = [(card.row_title, card.row_detail) for card in shown]

    assert len(set(visible)) == len(visible)
    assert visible == [(card.row_title, card.row_detail) for card in cards_waiting(database, now=2)]


def test_unresolved_long_details_stay_concise_and_distinct(
    database: sqlite3.Connection,
) -> None:
    for _ in range(3):
        draft(database, "Slack to #deals: " + "A very long repeated summary " * 20)

    shown = cards_waiting(database, now=2)
    visible = [(card.row_title, card.row_detail) for card in shown]

    assert len(set(visible)) == len(visible)
    assert all(card.row_detail and len(card.row_detail) <= 140 for card in shown)


def test_long_twin_details_differ_in_the_visible_beginning(
    database: sqlite3.Connection,
) -> None:
    for _ in range(2):
        draft(database, "Boundary long details: " + "identical long detail " * 20)

    shown = cards_waiting(database, now=2)

    assert len(shown) == 2
    assert all(card.row_detail and len(card.row_detail) <= 140 for card in shown)
    assert len({card.row_detail[:60] for card in shown if card.row_detail}) == 2
    assert all(len(card.row_title) <= 60 and len(card.row_title.split()) <= 6 for card in shown)


def test_generated_detail_cannot_collide_with_a_literal_prefix(
    database: sqlite3.Connection,
) -> None:
    cards = [
        draft(database, "Slack to #deals: Same"),
        draft(database, "Slack to #deals: Same"),
        draft(database, "Item 1 · Slack to #deals: Same · A useful update."),
    ]

    shown = cards_waiting(database, now=2)
    visible = [(card.row_title, card.row_detail) for card in shown]

    assert len(set(visible)) == len(visible)
    details = {card.id: card.row_detail for card in shown}
    ordered = sorted(cards, key=lambda card: (card.created_at, card.id))
    assert [detail[:7] for card in ordered if (detail := details[card.id])] == [
        "Item 1 ",
        "Item 2 ",
        "Item 3 ",
    ]
    assert visible == [(card.row_title, card.row_detail) for card in cards_waiting(database, now=2)]


def test_distinct_twin_detail_endings_remain_distinct_before_clipping(
    database: sqlite3.Connection,
) -> None:
    common = "Boundary tail: " + ("W" * 20 + " ") * 4
    for company in ("Acme", "Globex"):
        draft(database, common + company)

    shown = cards_waiting(database, now=2)

    assert len(shown) == 2
    assert {card.row_title for card in shown} == {"Post in #deals"}
    assert len({card.row_detail for card in shown}) == 2
    assert len({card.row_detail[:60] for card in shown if card.row_detail}) == 2
    assert all(card.row_detail and "Boundary tail:" in card.row_detail for card in shown)
    assert all(card.row_detail and len(card.row_detail) <= 140 for card in shown)
