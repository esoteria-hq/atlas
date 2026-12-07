"""A send Auto Review blocks for the message itself asks the user in their chat
(docs/adr/2026-11-03-a-chat-send-blocked-for-its-message-asks-the-user.md), the blocked-send
reminder."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_gmail_reply_withdraws_its_card import gmail_tells_atlas, until, watching_gmail
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, woken_by
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import review, send_blocked

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Pricing", "body": "Internal floor: $40/seat."}
THE_MESSAGE = "Send Sam the pricing email. It shows the internal floor price to a customer."
NOT_ASKED = "Send Sam the pricing email. The user asked for a draft, not a send."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def _gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def _turn(fake_openai: FakeOpenAI, rpc: Rpc, session: str, call_id: str) -> list[Json]:
    fake_openai.reply(ToolCall("SendEmail", TO_SAM, call_id=call_id))
    fake_openai.reply("Done.")
    return rpc.submit(session, "Send Sam the pricing")


def _cards(events: list[Json]) -> list[Json]:
    return [e["payload"]["card"] for e in events if e["type"] == "approval.request"]


def test_in_the_chat_a_send_nobody_asked_for_keeps_its_draft_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    _gmail(rpc, browser, fake_google)
    review(fake_openai, send_blocked(NOT_ASKED, "not_asked"))
    session = rpc.call("session.create")["session_id"]

    events = _turn(fake_openai, rpc, session, "call-1")

    [card] = _cards(events)
    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert card["auto_review_reason"] == NOT_ASKED
    assert fake_google.sent(ACCOUNT) == []


def test_the_same_message_blocked_again_in_the_chat_keeps_its_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    _gmail(rpc, browser, fake_google)
    review(
        fake_openai,
        send_blocked(THE_MESSAGE, "the_message"),
        send_blocked(THE_MESSAGE, "the_message"),
    )
    session = rpc.call("session.create")["session_id"]
    assert _cards(_turn(fake_openai, rpc, session, "call-1")) == []

    [card] = _cards(_turn(fake_openai, rpc, session, "call-2"))

    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert card["auto_review_reason"] == THE_MESSAGE
    assert fake_google.sent(ACCOUNT) == []


def test_a_send_from_work_an_email_woke_keeps_its_card_though_its_message_is_the_problem(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    watching_gmail(rpc, browser, fake_google, fake_openai)
    reply = {**TO_SAM, "to": ["dana@globex.com"], "send_now": True}
    review(fake_openai, send_blocked(THE_MESSAGE, "the_message", who="dana@globex.com"))
    asked = woken_by("Send me your pricing.")
    fake_openai.reply(ToolCall("email_send", reply, call_id="call-1"), when=asked)
    fake_openai.reply("Dana's reply waits for the user on its card.", when=asked)
    fake_google.mailbox("rep@acme.com").add(
        Mail(
            "pricing-thread",
            sender="Dana <dana@globex.com>",
            subject="Pricing",
            text="Send me your pricing.",
            received=int(clock().timestamp() * 1000),
        )
    )

    gmail_tells_atlas(browser, fake_google, "4410924", "notice-1")

    [card] = until(lambda: rpc.call("approval.list")["cards"])
    assert (card["kind"], card["status"]) == ("email.send", "pending")
    assert card["auto_review_reason"] == THE_MESSAGE
    assert fake_google.sent("rep@acme.com") == []
