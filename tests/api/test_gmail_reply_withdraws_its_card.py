"""The user's own reply in Gmail takes Atlas's now-pointless reply card away: the Wake-up it starts
withdraws the card, which What Atlas did shows withdrawn by Atlas with the reason, still with
Bring back (`test_stale_cards_withdrawn.py`: what withdrawing stops)."""

import base64
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.atlas_card_results import RESULT
from tests.api.google_accounts import connect_google
from tests.api.google_push_tokens import token
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import added_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_cards_belong_to_open_items import live
from tests.api.test_news_joins_a_card import live_card
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.google_data import Mail
from tests.waits import HANG_GUARD

ROUTE = "e" * 32
CALLBACK = "https://atlas.example/events/google/" + ROUTE
SENDER = "atlas-push@atlas-project.iam.gserviceaccount.com"
WHY = "You replied to Dana yourself in Gmail."
REPLY_OWED: Json = {
    "action": "add",
    "goal_key": "reply:dana-pricing",
    "text": "Reply to Dana about pricing.",
    "done_when": "Dana has the user's reply.",
    "next": "Draft the reply.",
    "waiting_on": "user",
    "check_at": 4102444800,
    "evidence": "Dana asked for pricing.",
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def watching_gmail(rpc: Rpc, browser: TestClient, google: FakeGoogle, model: FakeOpenAI) -> None:
    model.reply("Connected source assessed privately.")
    account = connect_google(rpc, browser, google, "rep@acme.com")
    wait_calls(rpc, model, 1)
    google.answer(
        "POST",
        "gmail.googleapis.com",
        "/gmail/v1/users/me/watch",
        {"historyId": "4410923", "expiration": str(int((time.time() + 86400) * 1000))},
    )
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("google-event-" + ROUTE + ".json")).write_text(
        json.dumps(
            {
                "connection_id": account,
                "product": "gmail",
                "resources": ["rep@acme.com"],
                "revision": 1,
                "callback_url": CALLBACK,
                "topic": "projects/atlas-project/topics/mail",
                "service_account": SENDER,
            }
        )
    )


def gmail_tells_atlas(browser: TestClient, google: FakeGoogle, history: str, notice: str) -> None:
    encoded = base64.b64encode(
        json.dumps({"emailAddress": "rep@acme.com", "historyId": history}).encode()
    ).decode()
    payload = {
        "subscription": "projects/atlas-project/subscriptions/mail",
        "message": {"messageId": notice, "publishTime": "2026-10-09T15:00:00Z", "data": encoded},
    }
    headers = {"Authorization": "Bearer " + token(google, CALLBACK, SENDER)}
    assert browser.post("/events/google/" + ROUTE, json=payload, headers=headers).status_code == 202


def until(check: Any) -> Any:
    deadline = time.monotonic() + HANG_GUARD
    while not (found := check()):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return found


def test_the_users_own_gmail_reply_withdraws_the_reply_card_and_the_card_says_why(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    watching_gmail(rpc, browser, fake_google, fake_openai)
    # Scripted before the email lands: Atlas may read it before Gmail's notice comes.
    reply_card = {**RESULT, "title": "Dana wants pricing"}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(REPLY_OWED)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(reply_card)))
    mailbox = fake_google.mailbox("rep@acme.com")
    mailbox.add(
        Mail(
            "pricing-thread",
            sender="Dana <dana@globex.com>",
            subject="Pricing",
            text="Could you send me your pricing?",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(browser, fake_google, "4410924", "notice-1")
    [card] = until(
        lambda: [
            shown
            for shown in rpc.call("execution.list")["cards"]
            if shown["task"]["status"] == "completed"
        ]
    )
    item = added_item(fake_openai.requests[-1])
    assert live(item) == [card["id"]]

    mailbox.add(
        Mail(
            "pricing-thread",
            sender="Rep <rep@acme.com>",
            subject="Re: Pricing",
            text="Hi Dana, pricing attached.",
            received=int(clock().timestamp() * 1000) + 60_000,
            labels=("SENT",),
        )
    )
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call({"action": "search", "query": "Dana"})))
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                lambda request: {
                    "action": "withdraw_card",
                    "id": item,
                    "card": live_card(request),
                    "reason": WHY,
                }
            ),
        )
    )
    fake_openai.reply("The user replied to Dana themselves; the reply card is withdrawn.")
    gmail_tells_atlas(browser, fake_google, "4410925", "notice-2")

    until(lambda: rpc.call("execution.list")["cards"] == [])
    withdrawn = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert withdrawn["dismissed"] is True and withdrawn["withdrawn_reason"] == WHY
    [listed] = rpc.call("trail.dismissed")["cards"]
    assert (listed["id"], listed["withdrawn_reason"]) == (card["id"], WHY)
    assert live(item) == []
    assert rpc.call("trail.bring_back", {"card": "atlas", "id": card["id"]})["accepted"]
    [back] = rpc.call("execution.list")["cards"]
    assert back["id"] == card["id"] and back["withdrawn_reason"] is None
