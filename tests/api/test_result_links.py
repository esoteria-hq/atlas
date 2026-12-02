"""After an approved card goes, it links to what it did in its own app, wherever the provider gives
a way there: the sent email in its thread, the calendar event (`atlas/approvals/result_links.py`;
the CRM record and a tool's item are `tests/approvals/test_result_links.py`'s)."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people

type Json = dict[str, Any]

_TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Contract", "body": "Hi Priya,\n\nThursday."}


@pytest.fixture(autouse=True)
def nobody_asked(fake_openai: FakeOpenAI) -> None:
    """Auto Review holds each invitation and comment here on its card, which these tests read
    (`test_ws_sends_now.py`: one the user asked for goes after review)."""
    hold_what_reaches_people(fake_openai)


def _approved(rpc: Rpc, fake_openai: FakeOpenAI, tool: str, arguments: Json) -> Json:
    """A chat card the model proposed with `tool`, approved: the card once it settled."""
    fake_openai.reply(ToolCall(tool, arguments, call_id="call-1"))
    fake_openai.reply("Done.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Do this, as asked: " + json.dumps(arguments))
    decide(rpc, card_of(events), "approve")
    return updates_until_settled(rpc)[-1]


def test_a_sent_gmail_links_to_its_thread_in_gmail(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    sent = _approved(rpc, fake_openai, "email_send", {"account": "rep@acme.com", **_TO_PRIYA})
    assert (sent["status"], sent["link_app"]) == ("sent", "Gmail")
    assert sent["link"] == (
        f"https://mail.google.com/mail/?authuser=rep%40acme.com#all/{sent['result_id']}"
    )


def test_a_sent_outlook_email_links_where_outlook_says_it_opens(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_microsoft: FakeMicrosoft
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, "rep@northwind.io")
    sent = _approved(rpc, fake_openai, "email_send", {"account": "rep@northwind.io", **_TO_PRIYA})
    assert (sent["status"], sent["link_app"]) == ("sent", "Outlook")
    assert sent["link"] == (
        f"https://outlook.office365.com/owa/?ItemID={sent['result_id']}&exvsurl=1"
    )


def test_a_booked_meeting_links_to_its_event_in_the_calendar(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    connect_google(rpc, browser, fake_google, "rep@acme.com")
    booked = _approved(
        rpc,
        fake_openai,
        "EditCalendarEvent",
        {
            "action": "create",
            "title": "Acme pricing",
            "start": "2026-10-13T15:00:00",
            "end": "2026-10-13T15:30:00",
            "attendees": ["priya@acme.com"],
        },
    )
    assert (booked["status"], booked["link_app"]) == ("sent", "Google Calendar")
    assert booked["link"] == (f"https://www.google.com/calendar/event?eid={booked['result_id']}")
