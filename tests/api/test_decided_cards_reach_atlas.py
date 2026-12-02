"""What the rep did with a card Atlas brought reaches the work that resumes: an edited send's
final words and its Open item, a dismissal with the item still open; Not now changes nothing."""

import json
import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.store import approvals, open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.google_accounts import connect_google
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Json, Rpc
from tests.api.test_routine_cards import wait_for_card
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_state
from tests.waits import HANG_GUARD

MAILBOX = "rep@acme.com"
DRAFT: Json = {
    "account": MAILBOX,
    "to": ["priya@acme.com"],
    "subject": "Pricing",
    "body": "Hi Priya, here is the pricing we discussed.",
}
EDITED = "Hi Priya, here is the pricing we discussed. I'll loop in our CTO."


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def prepared(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> tuple[Json, Json, str]:
    """Atlas's own look at a new connection, waiting on the email to Priya it prepared for an
    Open item: its Atlas card, the email's card and the item's id."""
    item = an_open_item("priya-pricing", "Send Priya the pricing.")
    fake_openai.reply(ToolCall("email_send", DRAFT))
    told = {
        **RESULT,
        "title": "Pricing for Priya is ready to send",
        "text": "A reply to Priya with the pricing is drafted.",
        "intent": "prepared_action",
        "open_item": item,
    }
    fake_openai.reply(ToolCall("PublishResultCard", told))
    connect_google(rpc, browser, fake_google, MAILBOX)
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["reviews"] and cards[0]["task"]["status"] == "waiting":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [email] = rpc.call("approval.list")["cards"]
    return cards[0], email, item


def decided_card(fake_openai: FakeOpenAI, card_id: str) -> Json:
    """The email card as the latest run request's Task note tells it, once it was decided."""
    for body in reversed(fake_openai.requests):
        try:
            cards = task_state(body)["action_cards"]
        except (IndexError, KeyError, ValueError):
            continue
        for card in json.loads(cards):
            if card["id"] == card_id and card["status"] not in {"pending", "sending"}:
                return card
    raise AssertionError("no run was told the card was decided")


def item_status(item: str) -> str:
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None
    return found.status


def test_an_edited_send_reaches_the_resumed_run_with_the_reps_words_and_its_open_item(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    work, email, item = prepared(rpc, browser, fake_openai, fake_google)
    fake_openai.reply("Priya has the pricing; the CTO intro is next.")

    rpc.call(
        "approval.decide",
        {"approval_id": email["id"], "decision": "approve", "edits": {"body": EDITED}},
    )
    wait_for_card(rpc, work["id"], "completed")

    [sent] = fake_google.sent(MAILBOX)
    assert "I'll loop in our CTO." in sent.body()
    told = decided_card(fake_openai, email["id"])
    assert told["status"] == "sent"
    assert told["what_went"]["body"] == EDITED
    assert told["what_went"]["to"] == ["priya@acme.com"]
    assert told["what_went"]["subject"] == "Pricing"
    assert told["edited_by_user"] == ["body"]
    assert told["open_item"]["id"] == item
    assert told["open_item"]["text"] == "Send Priya the pricing."


def test_a_dismissed_card_resumes_its_work_with_the_open_item_still_open(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    work, email, item = prepared(rpc, browser, fake_openai, fake_google)
    fake_openai.reply("Leaving the pricing with the rep.")

    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "dismiss"})
    wait_for_card(rpc, work["id"], "completed")

    told = decided_card(fake_openai, email["id"])
    assert told["status"] == "dismissed"
    assert (told["open_item"]["id"], told["open_item"]["status"]) == (item, "open")
    assert item_status(item) == "open"
    assert fake_google.sent(MAILBOX) == []


def test_not_now_leaves_the_work_waiting_and_tells_atlas_nothing(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    work, email, item = prepared(rpc, browser, fake_openai, fake_google)
    before = len(fake_openai.requests)

    rpc.call("approval.decide", {"approval_id": email["id"], "decision": "not_now"})
    time.sleep(1)

    task = rpc.call("execution.get", {"task_id": work["id"]})["card"]["task"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "approval")
    assert len(fake_openai.requests) == before
    assert item_status(item) == "open"
    with closing(connect()) as database:
        waiting = approvals.find_card(database, email["id"])
    assert waiting is not None and waiting.status == "pending"
