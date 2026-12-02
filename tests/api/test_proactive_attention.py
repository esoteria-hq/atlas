"""Proactive card attention is independent of pending outcome state and action permission."""

import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations.tokens import write_private
from tests.api.open_item_cards import an_open_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.review_assertions import assert_prepared_reviews
from tests.api.rpc import Rpc
from tests.api.test_linear_events import ROUTE, TEAM, body, post
from tests.api.test_proactive_notifications import comment, reviewing
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import connect
from tests.api.test_ws_linear import linear as linear
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.reviewer import hold_what_reaches_people
from tests.waits import HANG_GUARD

# The test clock's 15:00 UTC on 9 October; with no time zone set, the rep's next 8am is UTC's.
_NEXT_MORNING = datetime(2026, 10, 10, 8, 0, tzinfo=UTC)


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


def _morning_comes(clock: MovableClock) -> None:
    clock.now = _NEXT_MORNING


def test_a_set_aside_cards_pending_review_retains_its_owner_until_it_is_back(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    hold_what_reaches_people(fake_openai)
    from tests.api.test_linear_events import ambient

    ambient(rpc, browser)
    account = rpc.call("connection.list")["connections"][-1]["id"]
    fake_openai.reply(comment(account, "Confirming Friday for the pilot."))
    fake_openai.reply("The pilot confirmation waits for review.")
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    card, draft = reviewing(rpc)
    assert draft["execution_id"] == card["id"]
    assert rpc.call("execution.attention", {"task_id": card["id"], "action": "not_now"})["accepted"]
    assert rpc.call("execution.list")["cards"] == []
    [pending] = rpc.call("approval.list")["cards"]
    assert_prepared_reviews([pending], [draft])
    retained = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert_prepared_reviews(retained["reviews"], [draft])
    assert retained["task"]["wait_reason"] == "approval"
    _morning_comes(clock)
    [restored] = rpc.call("execution.list")["cards"]
    assert restored["id"] == card["id"]
    assert_prepared_reviews(restored["reviews"], [draft])


def test_setting_a_card_aside_preserves_pending_work_and_returns_the_same_card(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    from tests.fakes.fake_openai import ToolCall

    account = connect(rpc, browser)
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": "",
            "revision": 1,
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
            "ambient": True,
        },
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "bill-preserved",
                    "text": "Pay the real invoice.",
                    "done_when": "Invoice payment verified.",
                    "next": "Review the invoice.",
                    "waiting_on": "user",
                    "check_at": clock.now.timestamp() + 86400,
                    "evidence": "Verified invoice is unpaid.",
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "Invoice needs your review",
                    "text": "The unpaid invoice needs review.",
                    "category": "save",
                    "reason": "Avoid a verified late fee.",
                }
            ),
        )
    )
    post(browser, body(when=clock.now.timestamp()))
    deadline = time.monotonic() + HANG_GUARD
    while True:
        cards = rpc.call("execution.list")["cards"]
        if cards and cards[0]["task"]["status"] == "completed":
            break
        assert time.monotonic() < deadline
        time.sleep(0.02)
    identifier = cards[0]["id"]
    assert rpc.call("execution.attention", {"task_id": identifier, "action": "not_now"})["accepted"]
    assert rpc.call("execution.list")["cards"] == []
    _morning_comes(clock)
    assert rpc.call("execution.list")["cards"][0]["id"] == identifier
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems", file_call({"action": "search", "query": "Pay the real invoice"})
        )
    )
    fake_openai.reply("The invoice is still pending.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Check that postponing did not close the invoice.")
    assert "Invoice payment verified." in str(fake_openai.requests[-1]["input"])
    assert '"status": "open"' in str(fake_openai.requests[-1]["input"])


def test_a_dismissed_optional_opportunity_stays_quiet_until_its_evidence_changes(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = connect(rpc, browser)
    write_private(
        paths.credentials_dir() / ("linear-event-" + ROUTE + ".json"),
        {
            "connection_id": account,
            "routine_id": "",
            "revision": 1,
            "team_id": TEAM,
            "actions": ["update"],
            "secret": "webhook-secret-long",
            "ambient": True,
        },
    )
    result = {
        "title": "Customer pilot opportunity",
        "text": "The pilot could open a renewal conversation.",
        "category": "grow",
        "reason": "A supported opportunity, with no verified revenue.",
        "optional_opportunity": True,
        "opportunity_key": account + ":pilot",
        "evidence": ["Customer requested a pilot discussion."],
        "open_item": an_open_item(),
    }
    fake_openai.reply(ToolCall("PublishResultCard", result))
    assert post(browser, body(when=clock.now.timestamp())).status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    identifier = cards[0]["id"]
    rpc.call("execution.attention", {"task_id": identifier, "action": "dismiss"})
    before = len(fake_openai.requests)
    fake_openai.reply(ToolCall("PublishResultCard", result))
    assert post(browser, body(when=clock.now.timestamp() + 1), delivery="second").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while len(fake_openai.requests) <= before or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert rpc.call("execution.list")["cards"] == []
    assert rpc.call("execution.get", {"task_id": identifier})["card"]["dismissed"] is True
    result["evidence"] = ["Customer confirmed a paid pilot budget and requested a proposal."]
    result["text"] = (
        "The customer confirmed a pilot budget; a proposal can advance this opportunity."
    )
    fake_openai.reply(ToolCall("PublishResultCard", result))
    assert post(browser, body(when=clock.now.timestamp() + 2), delivery="third").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["id"] != identifier
    assert cards[0]["category"] == "grow"
    assert "no verified revenue" in cards[0]["category_reason"]
