"""What a card and a meeting are worth on the engine: a card that reaches someone on an open deal
carries that deal's value from the moment it is proposed (Grow or Save, how it was worked out and
where the amount was read), one that reaches nobody on a deal carries none, and a meeting carries
no money even with someone on an open deal."""

import json
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rolodex_page_seeds import pilot_how, write_pilot
from tests.api.rpc import Rpc
from tests.api.slack_cards import connect_esoteria
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.fakes.google_calendar import Event
from tests.fakes.reviewer import hold_what_reaches_people

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def pilot_value() -> Json:
    return {
        "amount_cents": 4_000_000,
        "currency": "USD",
        "book": "grow",
        "basis": "Acme pilot",
        "how": pilot_how(),
        "source": "HubSpot deal 18273645",
        "by": "atlas",
    }


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


@pytest.fixture
def pilot() -> str:
    """Priya at Acme, on Acme's open pilot deal of $40,000 read from HubSpot; the deal's key."""
    return write_pilot()


def proposed(fake_openai: FakeOpenAI, rpc: Rpc, tool: str, arguments: Json) -> Json:
    """The card a chat run's one call of `tool` proposed, as approval.request carried it."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Do this: " + json.dumps(arguments))
    return next(e for e in events if e["type"] == "approval.request")["payload"]["card"]


def test_an_email_to_someone_on_an_open_deal_carries_the_deals_value(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = proposed(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["sam@globex.com"], "cc": ["priya@acme.com"], "subject": "Pilot", "body": "Hi"},
    )

    assert card["value"] == {"deal_id": pilot, **pilot_value()}
    [listed] = rpc.call("approval.list")["cards"]
    assert listed["value"] == card["value"]


def test_an_email_to_nobody_on_a_deal_is_an_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = proposed(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["sam@globex.com"], "subject": "Lunch", "body": "Thursday?"},
    )

    assert card["value"] is None


def test_a_chat_card_on_an_open_deal_is_in_the_deals_book_and_any_other_is_an_answer(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    on_the_deal = proposed(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi"},
    )
    no_deal = proposed(
        fake_openai,
        rpc,
        "email_send",
        {"to": ["sam@globex.com"], "subject": "Lunch", "body": "Thursday?"},
    )

    assert (on_the_deal["category"], no_deal["category"]) == ("grow", "answer")
    listed = {card["id"]: card["category"] for card in rpc.call("approval.list")["cards"]}
    assert listed == {on_the_deal["id"]: "grow", no_deal["id"]: "answer"}


def test_an_invite_to_someone_on_an_open_deal_carries_its_value(
    fake_openai: FakeOpenAI, rpc: Rpc, pilot: str
) -> None:
    card = proposed(
        fake_openai,
        rpc,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Pilot review",
            "start": "2026-10-15T15:00:00Z",
            "end": "2026-10-15T15:30:00Z",
            "attendees": ["priya@acme.com"],
        },
    )

    assert card["value"] == {"deal_id": pilot, **pilot_value()}


def test_a_meeting_stays_without_money_even_with_someone_on_an_open_deal(
    rpc: Rpc, fake_google: FakeGoogle, pilot: str
) -> None:
    start = datetime(2026, 10, 10, 15, tzinfo=UTC)
    fake_google.calendar(ACCOUNT).add(
        Event(
            "pilot",
            "Pilot review",
            start,
            start.replace(hour=16),
            attendees=[(ACCOUNT, "accepted"), ("priya@acme.com", "accepted")],
        ),
        Event(
            "lunch",
            "Lunch",
            start.replace(hour=12),
            start.replace(hour=13),
            attendees=[(ACCOUNT, "accepted"), ("sam@globex.com", "accepted")],
        ),
    )

    meetings = rpc.call(
        "calendar.list", {"start": "2026-10-10T00:00:00Z", "end": "2026-10-11T00:00:00Z"}
    )["meetings"]

    assert [m["title"] for m in meetings] == ["Lunch", "Pilot review"]
    assert not any("stake" in m for m in meetings)


def test_a_slack_dm_to_someone_on_an_open_deal_carries_its_value_and_a_channel_none(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack, pilot: str
) -> None:
    connect_esoteria(rpc, browser, fake_slack)

    dm = proposed(fake_openai, rpc, "slack_send", {"people": ["priya@acme.com"], "text": "Hi"})
    channel = proposed(fake_openai, rpc, "slack_send", {"channel": "acme-deal", "text": "Hi"})

    assert dm["value"] == {"deal_id": pilot, **pilot_value()}
    assert channel["value"] is None
