"""Buying with the rep's Ramp Agent Card: with Ramp connected, `RequestCardPurchase` pays with the
Agent Card unless asked for a Link card, Link's cards listed after it under Pay with. Ramp doesn't
ask the rep itself, so the purchase card waits for the rep's Buy in Atlas; Buy has Ramp's
integration fetch the Agent Card's details into memory, and the cloud computer fills the checkout
and pays, once. A purchase over the fund's limits is refused before the card, and Ramp refusing
the card is said in Ramp's words. A restart in the middle of paying ends it unknown, never paid
twice. No card number or security code reaches the model, the database, a log or the wire
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md)."""

import json
import logging
import re
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_types import Page
from atlas.integrations.providers import Providers
from atlas.store.db import connect
from tests.api.action_decisions import woken_told
from tests.api.cloud_computers import name_cloud_computer
from tests.api.finance_chat import connect as connect_ramp
from tests.api.finance_chat import switch_finance
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_link import FakeLink, LinkCard, LinkUser
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.fake_ramp import (
    AGENT_CARD_CVV,
    AGENT_CARD_PAN,
    AGENT_CARD_TOOL,
    FakeRamp,
    fund,
)
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

PRIYA = FinanceUser("ru-priya", "priya@acme.com", "Priya", "Rao", "biz-acme")
SOFTWARE = fund("fund-software", "Software")
EVENTS = fund("fund-events", "Events", per_purchase=None, balance=300.0)
VISA = LinkCard("csmrpd_visa", "visa", "4242", nickname="Work Visa", is_default=True)
MAYA = LinkUser("lnkusr_maya", "maya@acme.com", "Maya Patel", cards=(VISA,))
CHECKOUT = "https://saastr.example/checkout"
BUY: Json = {
    "item": "SaaStr Annual 2027 ticket",
    "amount": "399.00",
    "currency": "USD",
    "merchant": "SaaStr",
    "merchant_url": "https://saastr.example",
    "pay_button": 7,
}


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"look_every": 0.01}


@pytest.fixture(autouse=True)
def ramp(
    rpc: Rpc, browser: TestClient, fake_ramp: FakeRamp, fake_cloud_computer: FakeCloudComputer
) -> FakeRamp:
    switch_finance(ramp=True, link=True)
    name_cloud_computer()
    connect_ramp(rpc, browser, fake_ramp, PRIYA)
    fake_ramp.agent_card_funds(SOFTWARE, EVENTS)
    fake_cloud_computer.page(
        CHECKOUT, title="Checkout · SaaStr", snapshot="Total $399.00\n[7] Pay now"
    )
    fake_cloud_computer.picture = "Y29uZmlybWVk"
    return fake_ramp


def connect_link(rpc: Rpc, browser: TestClient, fake_link: FakeLink) -> None:
    fake_link.add_user(MAYA)
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    browser.get("/oauth/callback", params=fake_link.returned(url, MAYA))


def propose(fake_openai: FakeOpenAI, rpc: Rpc, **given: Any) -> tuple[str, list[Json]]:
    """A chat run in which the model opens the checkout and calls RequestCardPurchase once."""
    fake_openai.reply(ToolCall("OpenUrl", {"url": CHECKOUT}, call_id="call-0"))
    fake_openai.reply(ToolCall("RequestCardPurchase", {**BUY, **given}, call_id="call-1"))
    fake_openai.reply("It's waiting for your Buy.")
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Buy me a ticket to SaaStr Annual")


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def fills(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/browser/fill-and-pay"]


def card_asks(fake_ramp: FakeRamp) -> list[Json]:
    return [arguments for tool, arguments, _ in fake_ramp.tool_calls if tool == AGENT_CARD_TOOL]


def test_paying_with_the_ramp_agent_card_waits_for_approve_then_fills_the_checkout_once(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    _, events = propose(fake_openai, rpc)

    card = card_of(events)
    assert (card["kind"], card["status"]) == ("finance.buy", "pending")
    assert card["summary"] == (
        "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with your Ramp Agent Card (Software)"
    )
    assert card["purchase"] == {
        "provider": "ramp",
        "app": "Ramp",
        "item": "SaaStr Annual 2027 ticket",
        "merchant": "SaaStr",
        "site": "https://saastr.example",
        "amount": {"amount_minor": 39900, "currency": "USD", "display": "$399.00"},
        "lines": [{"label": "1 x SaaStr Annual 2027 ticket", "value": "$399.00"}],
        "card": "Ramp Agent Card (Software)",
        "pay_with": ["Ramp Agent Card (Software)", "Ramp Agent Card (Events)"],
        "status": None,
        "test": False,
        "outcome": None,
        "confirmation": None,
        "receipt": None,
    }
    said = tool_output(fake_openai)
    assert said["approval_id"] == card["id"]
    assert "waits for the user's Pay" in said["message"]
    assert "don't say it's bought" in said["message"]
    assert card_asks(ramp) == []
    assert fills(fake_cloud_computer) == []

    decide(rpc, card, "approve")
    updates = updates_until_settled(rpc)

    assert [u["purchase"]["status"] for u in updates][-2:] == [
        "Approved: paying on the site",
        "Paid",
    ]
    paid = updates[-1]
    assert paid["status"] == "sent"
    assert paid["purchase"]["outcome"] == (
        "Paid $399.00 at SaaStr with your Ramp Agent Card ending 5678: Paid with the card ending"
        " 5678: the site confirmed the order."
    )
    assert rpc.call("approval.picture", {"approval_id": paid["id"]})["jpeg"] == "Y29uZmlybWVk"
    [asked] = card_asks(ramp)
    assert {k: v for k, v in asked.items() if k != "rationale"} == {
        "fund_id": "fund-software",
        "amount": "399.00",
        "currency_code": "USD",
        "merchant_name": "SaaStr",
        "merchant_url": "https://saastr.example",
        "merchant_country_code": "US",
    }
    assert asked["rationale"]
    [fill] = fills(fake_cloud_computer)
    assert (fill["ref"], fill["expected_evidence"]) == (7, "test-observed-target")
    assert (fill["card"]["expiry_month"], fill["card"]["expiry_year"]) == (9, 2029)
    assert fill["card"]["billing_address"]["region"] == "CA"
    clock.now += timedelta(seconds=30)
    rpc.call("approval.list")
    assert len(fills(fake_cloud_computer)) == 1
    # A chat card that spends: its outcome woke Atlas (`api/chat_wakes.py`), queued before
    # "Paid" went out; the woken turn is let finish before reading what it was told.
    rpc.settle_review_turns()
    told = woken_told(fake_openai.requests)
    assert "with your Ramp Agent Card ending 5678" in told


def test_with_link_connected_too_the_ramp_agent_card_pays_and_links_cards_follow_it(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, ramp: FakeRamp, fake_link: FakeLink
) -> None:
    connect_link(rpc, browser, fake_link)

    _, events = propose(fake_openai, rpc)

    purchase = card_of(events)["purchase"]
    assert (purchase["provider"], purchase["card"]) == ("ramp", "Ramp Agent Card (Software)")
    assert purchase["pay_with"] == [
        "Ramp Agent Card (Software)",
        "Ramp Agent Card (Events)",
        "Visa ending 4242",
    ]
    assert fake_link.spend_requests == {}
    said = tool_output(fake_openai)["message"]
    assert "The user could pay with Ramp Agent Card (Events), Visa ending 4242 instead" in said


def test_pay_with_a_link_card_asks_link_and_follows_it_rather_than_approve(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    ramp: FakeRamp,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    connect_link(rpc, browser, fake_link)

    _, events = propose(fake_openai, rpc, pay_with="Visa 4242")

    card = card_of(events)
    assert (card["purchase"]["provider"], card["purchase"]["card"]) == ("link", "Visa ending 4242")
    assert card["purchase"]["status"] == "Waiting for you in Link"
    assert fake_link.only_spend_request().asked["payment_details"] == "csmrpd_visa"
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")
    fake_link.allow(fake_link.only_spend_request().id)
    clock.now += timedelta(seconds=5)
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fills(fake_cloud_computer)) == 1
    assert card_asks(ramp) == []


def test_pay_with_names_a_ramp_fund(fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp) -> None:
    _, events = propose(fake_openai, rpc, pay_with="Events", amount="99.00")

    assert card_of(events)["purchase"]["card"] == "Ramp Agent Card (Events)"


def test_a_purchase_over_the_funds_ramp_limit_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp
) -> None:
    _, events = propose(fake_openai, rpc, amount="799.00")

    assert tool_output(fake_openai)["error"] == (
        "$799.00 is over the Software fund's Ramp limit of $500.00 a purchase, so Atlas didn't"
        " propose it. Ask your Ramp admin to raise it, or pay with another card."
    )
    assert not [e for e in events if e["type"] == "approval.request"]
    assert card_asks(ramp) == []


def test_a_purchase_over_whats_left_on_the_fund_is_refused_in_ramps_terms(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp
) -> None:
    propose(fake_openai, rpc, pay_with="Events")

    assert tool_output(fake_openai)["error"] == (
        "$399.00 is over what's left on the Events fund in Ramp ($300.00), so Atlas didn't"
        " propose it. Ask your Ramp admin to raise it, or pay with another card."
    )


def test_ramp_refusing_the_agent_card_fails_the_card_in_ramps_words_and_nothing_is_filled(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    _, events = propose(fake_openai, rpc)
    ramp.fail(AGENT_CARD_TOOL, "SaaStr isn't an allowed merchant for the Software fund.")

    decide(rpc, card_of(events), "approve")
    settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "Ramp said: SaaStr isn't an allowed merchant for the Software fund. Nothing was charged.",
    )
    assert settled["purchase"]["status"] == "Not paid"
    assert settled["purchase"]["receipt"] is None
    assert fills(fake_cloud_computer) == []


def test_a_paid_purchases_receipt_names_the_card_that_paid_the_order_and_its_page(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, events = propose(fake_openai, rpc)
    order_page = "https://saastr.example/orders/GNG-20931"
    fake_cloud_computer.checkout = CheckoutResult(
        "confirmed",
        "Paid with the card ending 5678: the site confirmed the order.",
        page=Page(
            order_page,
            "Order confirmed · SaaStr",
            "Thanks for your order!\nOrder number: GNG-20931\nTotal $399.00\n[3] View receipt",
        ),
    )

    decide(rpc, card_of(events), "approve")
    paid = updates_until_settled(rpc)[-1]

    assert paid["status"] == "sent"
    assert paid["purchase"]["receipt"] == {
        "paid_with": "Ramp ·· 5678",
        "order": "GNG-20931",
        "page": order_page,
    }


def test_dismissing_a_ramp_purchase_buys_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, events = propose(fake_openai, rpc)

    dismissed = decide(rpc, card_of(events), "dismiss")

    assert dismissed["purchase"]["status"] == "Dismissed"
    assert card_asks(ramp) == []
    assert fills(fake_cloud_computer) == []


def test_a_routines_run_buying_waits_for_the_users_buy_and_pays_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, ramp: FakeRamp, fake_cloud_computer: FakeCloudComputer
) -> None:
    fake_openai.reply(ToolCall("OpenUrl", {"url": CHECKOUT}, call_id="call-0"))
    fake_openai.reply(ToolCall("RequestCardPurchase", BUY, call_id="call-1"))
    fake_openai.reply("The ticket waits for your Buy.")
    routine = rpc.call(
        "routine.save",
        {
            "name": "SaaStr ticket",
            "instruction": "Buy a SaaStr Annual ticket once sales open",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    rpc.call("routine.run", {"routine_id": routine["id"]})

    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("approval.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = cards
    assert (card["kind"], card["status"]) == ("finance.buy", "pending")
    assert card["purchase"]["status"] is None
    assert card_asks(ramp) == []
    assert fills(fake_cloud_computer) == []


def test_a_checkout_atlas_cant_fill_asks_the_rep_to_take_over(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_cloud_computer: FakeCloudComputer
) -> None:
    _, events = propose(fake_openai, rpc)
    fake_cloud_computer.checkout = CheckoutResult(
        "take_over", "The card fields are in a frame Atlas can't type into."
    )

    decide(rpc, card_of(events), "approve")
    settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "The card fields are in a frame Atlas can't type into. Nothing was paid yet: take over on"
        " the Screen and finish the checkout, or ask Atlas to buy it again.",
    )


def test_a_restart_after_the_card_was_fetched_ends_it_unknown_and_never_fills_twice(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    session_id, events = propose(fake_openai, rpc)
    hold = fake_cloud_computer.checkout_hold = Hold()
    decide(rpc, card_of(events), "approve")
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(ramp.provider()),
        cloud_computer=fake_cloud_computer.client(),
        look_every=0.01,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        again = Rpc(socket)
        clock.now += timedelta(minutes=5)
        again.call("approval.list")
        history = again.call("session.history", {"session_id": session_id})
    hold.release()

    reply = history["messages"][-1]
    card = next(part["card"] for part in reply["parts"] if part["kind"] == "approval")
    assert (card["status"], card["problem"]) == (
        "unknown",
        "Atlas can't tell whether the purchase went through: check your Ramp transactions and the"
        " site before trying again.",
    )
    assert len(card_asks(ramp)) == 1
    assert len(fills(fake_cloud_computer)) == 1


def test_no_agent_card_number_or_security_code_reaches_the_model_the_database_logs_or_the_wire(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    frames: list[str] = []
    socket = rpc._socket  # pyright: ignore[reportPrivateUsage] - the test records the frames the engine sends
    receive = socket.receive_json

    def recorded() -> Any:
        frame = receive()
        frames.append(json.dumps(frame))
        return frame

    socket.receive_json = recorded  # pyright: ignore[reportAttributeAccessIssue] - the recorder replaces the test socket's own reader
    session_id, events = propose(fake_openai, rpc)
    decide(rpc, card_of(events), "approve")
    updates_until_settled(rpc)
    rpc.settle_review_turns()
    fake_openai.reply("Booked.")
    rpc.submit(session_id, "Did it go through?")
    rpc.call("session.history", {"session_id": session_id})
    rpc.call("approval.list")

    assert fills(fake_cloud_computer)[0]["card"]["number"] == AGENT_CARD_PAN
    assert fills(fake_cloud_computer)[0]["card"]["cvc"] == AGENT_CARD_CVV
    with closing(connect()) as database:
        dump = "\n".join(database.iterdump())
    model = json.dumps([*fake_openai.requests, *fake_openai.side_requests])
    logs = "\n".join(f"{r.getMessage()} {r.exc_text or ''}" for r in caplog.records)
    assert frames and "Paid" in dump and "RequestCardPurchase" in model and logs
    for place, words in {
        "database": dump,
        "model": model,
        "logs": logs,
        "wire": "\n".join(frames),
    }.items():
        assert not _holds_card(words), place


def _holds_card(words: str) -> bool:
    digits = re.sub(r"[\s-]", "", words)
    security_code = re.compile(rf"(?<![0-9A-Za-z]){AGENT_CARD_CVV}(?![0-9A-Za-z])")
    return AGENT_CARD_PAN in digits or bool(security_code.search(words))
