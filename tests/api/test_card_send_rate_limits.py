"""A card's send the provider rate limits: the card says so while Atlas waits to try again, Grok
Bot's "{connector} is rate limiting, retrying in {n} s", and ends saying nothing was sent once
Atlas gives up (`.scratch/chat-cards/issues/15-grok-bot-draft-details.md`)."""

import json
from typing import Any

from fastapi.testclient import TestClient

from tests.api.conftest import Waits
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall

type Json = dict[str, Any]

GMAIL = "vivek@esoteria.ai"
TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi Priya."}


def _card(rpc: Rpc, fake_openai: FakeOpenAI) -> Json:
    fake_openai.reply(ToolCall("email_send", {"account": GMAIL, **TO_PRIYA}, call_id="call-1"))
    fake_openai.reply("Ready for your Send.")
    session = rpc.call("session.create")["session_id"]
    return card_of(rpc.submit(session, "Email Priya: " + json.dumps(TO_PRIYA)))


def test_the_card_says_gmail_is_rate_limiting_while_atlas_waits_to_try_again(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    waits: Waits,
    clock: MovableClock,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    card = _card(rpc, fake_openai)
    fake_google.busy_gmail_sends(GMAIL, 1, retry_after=4)
    waits.hold = Hold()

    decide(rpc, card, "approve")
    waits.hold.wait_reached()
    # Told before the wait began; read while it lasts.
    updates = [e["payload"]["card"] for e in rpc.received() if e["type"] == "approval.update"]
    retry_at = clock.now.timestamp() + 4
    waits.hold.release()

    limited = updates[-1]
    assert limited["status"] == "sending"
    assert limited["rate_limited"] == {
        "provider": "Gmail",
        "retry_at": retry_at,
    }
    settled = updates_until_settled(rpc)[-1]
    assert (settled["status"], settled["rate_limited"]) == ("sent", None)
    assert len(fake_google.sent(GMAIL)) == 1


def test_a_send_still_rate_limited_ends_saying_nothing_was_sent(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    waits: Waits,
) -> None:
    connect_google(rpc, browser, fake_google, GMAIL)
    card = _card(rpc, fake_openai)
    fake_google.busy_gmail_sends(GMAIL, 20)

    decide(rpc, card, "approve")
    settled = updates_until_settled(rpc)[-1]

    assert settled["status"] == "failed"
    assert settled["problem"] == (
        "Gmail is still rate limiting, so nothing was sent. Try again in a few minutes."
    )
    assert settled["rate_limited"] is None
    assert fake_google.sent(GMAIL) == []
    assert waits
