"""Buying with the rep's Link wallet: once Atlas has filled a checkout on its cloud computer,
`RequestCardPurchase` records the pay button's evidence, makes Link's spend request at once and
proposes a purchase card (`finance.buy`) showing the item, merchant, amount and the Link card
paying, waiting for the rep in Link. The engine's `link.purchases` job follows Link every look: the
rep's Allow fetches the one-time card into memory and the cloud computer fills the checkout and
pays, once; Deny or 30 minutes' silence charges nothing and says so; a purchase over a Link limit is
refused before anyone is asked; a checkout Atlas can't fill asks the rep to take over; a restart in
the middle of paying ends it unknown, never paid twice. No card number or security code reaches the
model, the database, a log or the wire
(docs/adr/2026-10-12-card-numbers-go-from-the-server-to-the-checkout-never-to-the-model.md)."""

import json
import logging
import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_types import Page
from atlas.integrations.providers import Providers
from atlas.store import purchases
from atlas.store.db import connect
from atlas.store.jobs import find_job, job_runs
from tests.api.action_decisions import decided_told
from tests.api.cloud_computers import name_cloud_computer
from tests.api.finance_chat import switch_finance
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.api.tool_results import result_item
from tests.api.tool_runs import in_computer_use
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_link import (
    TEST_CARD_CVC,
    TEST_CARD_NUMBER,
    FakeLink,
    LinkCard,
    LinkUser,
    holds_test_card,
)
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.side_calls import is_side_call
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

VISA = LinkCard("csmrpd_visa", "visa", "4242", nickname="Work Visa", is_default=True)
AMEX = LinkCard("csmrpd_amex", "amex", "0005", nickname="Personal")
MAYA = LinkUser("lnkusr_maya", "maya@acme.com", "Maya Patel", cards=(VISA, AMEX))
CHECKOUT = "https://saastr.example/checkout"
BUY: Json = {
    "item": "SaaStr Annual 2027 ticket",
    "amount": "399.00",
    "currency": "USD",
    "merchant": "SaaStr",
    "merchant_url": "https://saastr.example",
    "pay_button": 7,
}
LOOK = timedelta(seconds=5)


@pytest.fixture
def app_options() -> dict[str, Any]:
    # The engine looks for its due jobs every hundredth of a second; the clock says when.
    return {"look_every": 0.01}


@pytest.fixture(autouse=True)
def wallet(
    rpc: Rpc, browser: TestClient, fake_link: FakeLink, fake_cloud_computer: FakeCloudComputer
) -> FakeLink:
    switch_finance(link=True)
    name_cloud_computer()
    fake_link.add_user(MAYA)
    fake_cloud_computer.page(
        CHECKOUT, title="Checkout · SaaStr", snapshot="Total $399.00\n[7] Pay now"
    )
    fake_cloud_computer.picture = "Y29uZmlybWVk"
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    browser.get("/oauth/callback", params=fake_link.returned(url, MAYA))
    return fake_link


def propose(fake_openai: FakeOpenAI, rpc: Rpc, **given: Any) -> tuple[str, list[Json]]:
    """A chat run in which the model has its computerUse Subagent open the checkout in the chat's
    browser, then calls RequestCardPurchase once."""

    def chat(body: Json) -> bool:
        return not in_computer_use(body) and not is_side_call(body)

    start = {
        "subagent_type": "computerUse",
        "description": "SaaStr's checkout",
        "prompt": f"Open {CHECKOUT} and report the total.",
        "run_in_background": False,
    }
    fake_openai.reply(ToolCall("Task", start, call_id="start"), when=chat)
    fake_openai.reply(
        ToolCall("OpenUrl", {"url": CHECKOUT}, call_id="call-0"), when=in_computer_use
    )
    fake_openai.reply("Status: done\nTotal $399.00.", when=in_computer_use)
    fake_openai.reply(
        ToolCall("RequestCardPurchase", {**BUY, **given}, call_id="call-1"), when=chat
    )
    fake_openai.reply("It's waiting for you in Link.", when=chat)
    session_id = rpc.call("session.create")["session_id"]
    return session_id, rpc.submit(session_id, "Buy me a ticket to SaaStr Annual")


def tool_output(fake_openai: FakeOpenAI) -> Json:
    item = result_item(fake_openai, "call-1")
    return json.loads(item["output"])


def look(clock: MovableClock) -> None:
    """The next look of the engine's jobs comes due."""
    clock.now += LOOK


def fills(fake_cloud_computer: FakeCloudComputer) -> list[Json]:
    return [r.body for r in fake_cloud_computer.requests if r.path == "/browser/fill-and-pay"]


def test_finance_buy_makes_links_spend_request_and_proposes_a_purchase_card_waiting_in_link(
    fake_openai: FakeOpenAI, rpc: Rpc, wallet: FakeLink
) -> None:
    session_id, events = propose(fake_openai, rpc)

    card = card_of(events)
    request = wallet.only_spend_request()
    assert (card["kind"], card["status"], card["session_id"]) == (
        "finance.buy",
        "pending",
        session_id,
    )
    assert card["summary"] == (
        "Buy SaaStr Annual 2027 ticket from SaaStr for $399.00 with Visa ending 4242"
    )
    assert card["purchase"] == {
        "provider": "link",
        "app": "Link",
        "item": "SaaStr Annual 2027 ticket",
        "merchant": "SaaStr",
        "site": "https://saastr.example",
        "amount": {"amount_minor": 39900, "currency": "USD", "display": "$399.00"},
        "lines": [{"label": "1 x SaaStr Annual 2027 ticket", "value": "$399.00"}],
        "card": "Visa ending 4242",
        "pay_with": ["Visa ending 4242", "Amex ending 0005"],
        "status": "Waiting for you in Link",
        "test": False,
        "outcome": None,
        "confirmation": None,
        "receipt": None,
    }
    asked = request.asked
    assert {k: v for k, v in asked.items() if k != "context"} == {
        "amount": 39900,
        "currency": "usd",
        "merchant_name": "SaaStr",
        "merchant_url": "https://saastr.example",
        "payment_details": "csmrpd_visa",
        "line_items": [{"name": "SaaStr Annual 2027 ticket", "quantity": 1, "unit_amount": 39900}],
        "credential_type": "card",
        "idempotency_key": card["id"],
        "test": False,
    }
    assert len(asked["context"]) >= 100
    said = tool_output(fake_openai)
    assert said["approval_id"] == card["id"]
    assert "waits for the user's Allow in Link" in said["message"]
    assert "don't say it's bought" in said["message"]
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]
    with pytest.raises(RpcError):
        decide(rpc, card, "approve")


def test_allowed_in_link_fills_the_checkout_once_and_the_card_shows_the_confirmation(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    session_id, _ = propose(fake_openai, rpc)

    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    updates = updates_until_settled(rpc)

    assert [u["purchase"]["status"] for u in updates] == [
        "Allowed in Link: paying on the site",
        "Paid",
    ]
    paid = updates[-1]
    assert paid["status"] == "sent"
    assert paid["purchase"]["outcome"] == (
        "Paid $399.00 at SaaStr with Link's one-time card ending 1984: Paid with the card ending"
        " 1984: the site confirmed the order."
    )
    assert paid["purchase"]["confirmation"] == "Total $399.00\n[7] Pay now"
    # The page names no order, so the receipt names none.
    assert paid["purchase"]["receipt"] == {
        "paid_with": "Link ·· 1984",
        "order": None,
        "page": CHECKOUT,
    }
    assert rpc.call("approval.picture", {"approval_id": paid["id"]})["jpeg"] == "Y29uZmlybWVk"
    [fill] = fills(fake_cloud_computer)
    assert (fill["ref"], fill["expected_evidence"], fill["card"]["expiry_month"]) == (
        7,
        "test-observed-target",
        11,
    )
    look(clock)
    look(clock)
    assert len(fills(fake_cloud_computer)) == 1
    fake_openai.reply("You're booked.")
    rpc.submit(session_id, "Did it go through?")
    told = decided_told(fake_openai.requests[-1])
    assert "Paid $399.00 at SaaStr with Link's one-time card ending 1984" in told


def test_denied_in_link_charges_nothing_and_says_so(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    propose(fake_openai, rpc)

    wallet.deny(wallet.only_spend_request().id)
    look(clock)
    [denied] = updates_until_settled(rpc)

    assert (denied["status"], denied["problem"], denied["purchase"]["status"]) == (
        "failed",
        "You denied it in Link. Nothing was charged.",
        "Denied in Link",
    )
    assert fills(fake_cloud_computer) == []
    assert wallet.asked("GET", f"/spend_requests/{wallet.only_spend_request().id}")[-1].query == {}


def test_thirty_minutes_without_an_answer_expires_it_and_charges_nothing(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    propose(fake_openai, rpc)

    clock.now += timedelta(minutes=29)
    look(clock)
    clock.now += timedelta(minutes=1)
    [expired] = updates_until_settled(rpc)

    assert (expired["status"], expired["problem"], expired["purchase"]["status"]) == (
        "failed",
        "It expired in Link: nobody allowed it within 30 minutes. Nothing was charged.",
        "Expired: not allowed within 30 minutes",
    )
    assert fills(fake_cloud_computer) == []


def test_cancel_on_the_card_cancels_the_spend_request_in_link(
    fake_openai: FakeOpenAI, rpc: Rpc, wallet: FakeLink, clock: MovableClock
) -> None:
    _, events = propose(fake_openai, rpc)

    cancelled = decide(rpc, card_of(events), "dismiss")
    look(clock)
    rpc.call("approval.list")

    assert cancelled["purchase"]["status"] == "Cancelled"
    request = wallet.only_spend_request()
    assert wallet.asked("POST", f"/spend_requests/{request.id}/cancel")
    assert request.status == "canceled"


def test_a_purchase_over_a_link_limit_is_refused_before_anyone_is_asked(
    fake_openai: FakeOpenAI, rpc: Rpc, wallet: FakeLink
) -> None:
    _, events = propose(fake_openai, rpc, amount="1299.00")

    said = tool_output(fake_openai)
    assert said["error"] == (
        "$1,299.00 is over your Link limit of $500.00 a purchase, so Atlas didn't ask you in"
        " Link. Raise the limit in Link, or buy it yourself."
    )
    assert wallet.spend_requests == {}
    assert not [e for e in events if e["type"] == "approval.request"]


def test_paying_with_a_named_link_card(fake_openai: FakeOpenAI, rpc: Rpc, wallet: FakeLink) -> None:
    _, events = propose(fake_openai, rpc, pay_with="Amex ending 0005")

    assert card_of(events)["purchase"]["card"] == "Amex ending 0005"
    assert wallet.only_spend_request().asked["payment_details"] == "csmrpd_amex"


def test_in_links_test_mode_the_spend_request_asks_for_a_test_card(
    fake_openai: FakeOpenAI, rpc: Rpc, wallet: FakeLink
) -> None:
    config = paths.config_file()
    config.write_text(config.read_text().replace("finance:\n", "finance:\n  link:\n    test: on\n"))

    _, events = propose(fake_openai, rpc)

    assert card_of(events)["purchase"]["test"] is True
    assert wallet.only_spend_request().asked["test"] is True


def test_a_checkout_atlas_cant_fill_asks_the_rep_to_take_over(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    propose(fake_openai, rpc)
    fake_cloud_computer.checkout = CheckoutResult(
        "take_over", "The card fields are in a frame Atlas can't type into."
    )

    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "The card fields are in a frame Atlas can't type into. Nothing was paid yet: take over on"
        " the Screen and finish the checkout. Link's one-time card ending 1984 works until"
        " 2026-10-10T03:00:00Z; find it in Link.",
    )


def test_a_declined_card_fails_in_the_sites_words(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    propose(fake_openai, rpc)
    fake_cloud_computer.checkout = CheckoutResult(
        "declined", "Your card was declined.", page=Page(CHECKOUT, "Checkout", "Declined")
    )

    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    settled = updates_until_settled(rpc)[-1]

    assert (settled["status"], settled["problem"]) == (
        "failed",
        "The site declined the card: Your card was declined. Nothing was charged.",
    )
    assert settled["purchase"]["receipt"] is None


def test_a_restart_in_the_middle_of_paying_ends_it_unknown_and_never_pays_twice(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    session_id, events = propose(fake_openai, rpc)
    hold = fake_cloud_computer.checkout_hold = Hold()
    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    hold.wait_reached()

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(wallet.provider()),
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
    assert card["id"] == card_of(events)["id"]
    assert (card["status"], card["problem"]) == (
        "unknown",
        "Atlas can't tell whether the purchase went through: check your Link activity and the"
        " site before trying again.",
    )
    assert len(fills(fake_cloud_computer)) == 1


def test_a_restart_while_the_purchase_waits_in_link_keeps_the_card_waiting(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    """The engine starting again follows a waiting purchase at once (`EngineJobs.wake`): Link
    still waits for the user, so the card waits too, until Link's own answer settles it."""
    _, events = propose(fake_openai, rpc)
    card_id = card_of(events)["id"]
    request = wallet.only_spend_request().id

    restarted = create_app(
        openai=fake_openai.client(),
        clock=clock,
        providers=Providers(wallet.provider()),
        cloud_computer=fake_cloud_computer.client(),
        look_every=0.01,
    )
    with rep_client(restarted) as client, client.websocket_connect("/ws") as socket:
        again = Rpc(socket)
        asked_before = len(wallet.asked("GET", f"/spend_requests/{request}"))
        look(clock)
        until(lambda: len(wallet.asked("GET", f"/spend_requests/{request}")) > asked_before or None)
        [waiting] = again.call("approval.list")["cards"]
        assert (waiting["id"], waiting["status"], waiting["purchase"]["status"]) == (
            card_id,
            "pending",
            "Waiting for you in Link",
        )

        wallet.deny(request)
        look(clock)
        # Both engines follow the purchase on one profile, so either may settle it: read the
        # card, not the restarted engine's own update.
        denied = until(
            lambda: next(
                (
                    card
                    for card in again.call("approval.list", {"include_recent": True})["cards"]
                    if card["id"] == card_id and card["status"] != "pending"
                ),
                None,
            )
        )
    assert (denied["id"], denied["status"], denied["problem"]) == (
        card_id,
        "failed",
        "You denied it in Link. Nothing was charged.",
    )
    assert fills(fake_cloud_computer) == []


def test_forget_everything_in_the_middle_of_paying_ends_it_unknown_and_never_pays_twice(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    """Forget everything stops the engine's loops, the purchases job's among them, as a restart
    does: the run paying is cut off, the card goes with its chat, and the next run pays nothing
    again (docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""
    propose(fake_openai, rpc)
    hold = fake_cloud_computer.checkout_hold = Hold()
    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    hold.wait_reached()

    rpc.call("rep.forget")  # allow-word: rep - the method's name
    hold.release()
    look(clock)

    with closing(connect()) as database:

        def past_the_cut_off() -> list[str] | None:
            done = [r.status for r in job_runs(database) if r.job_id == purchases.JOB]
            ended = "cut_off" in done[:-1] and done[-1] != "running"
            return done if ended else None

        runs = until(past_the_cut_off)
        left = database.execute("SELECT status FROM approvals WHERE kind = 'finance.buy'")
        cards = left.fetchall()
    # Cut off as Forget everything began; the next run, with the card forgotten, pays nothing.
    assert runs[runs.index("cut_off") + 1] == "ok"
    assert cards == []
    assert len(fills(fake_cloud_computer)) == 1


def test_a_checkout_that_takes_minutes_is_paid_once_and_recorded(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    """PR #134 issue 09: a checkout can outrun any lease picked for it. While it goes on, the job
    stays the engine's, and the purchase ends paid, not cut off and unknown."""
    propose(fake_openai, rpc)
    hold = fake_cloud_computer.checkout_hold = Hold()
    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    hold.wait_reached()

    with closing(connect()) as database:
        for _ in range(15):  # five minutes, in steps of 20 seconds
            clock.now += timedelta(seconds=20)
            deadline = time.monotonic() + HANG_GUARD
            # Held for longer than the engine's loop may be blocked for a while (a slow step).
            while (find_job(database, purchases.JOB).lease_until or 0) <= clock().timestamp() + 120:
                assert time.monotonic() < deadline, "the purchases job may lose its lease"
                time.sleep(0.01)
        hold.release()
        updates = updates_until_settled(rpc)
        statuses = [run.status for run in job_runs(database) if run.job_id == purchases.JOB]

    assert (updates[-1]["status"], updates[-1]["purchase"]["status"]) == ("sent", "Paid")
    assert len(fills(fake_cloud_computer)) == 1
    assert "cut_off" not in statuses


def test_a_checkout_that_hangs_is_cut_off_ends_unknown_and_is_never_paid_twice(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    """A checkout that never answers doesn't hold the purchases job forever: past the longest a
    run of it may take, the run is cut off and recorded, and the next run ends the purchase
    unknown (it may have been paid), never paying it again."""
    propose(fake_openai, rpc)
    hold = fake_cloud_computer.checkout_hold = Hold()
    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    hold.wait_reached()

    with closing(connect()) as database:
        deadline = time.monotonic() + HANG_GUARD
        while not [r for r in job_runs(database) if r.status == "cut_off"]:
            assert time.monotonic() < deadline, "the hung checkout was never cut off"
            clock.now += timedelta(minutes=1)
            time.sleep(0.05)
        clock.now += timedelta(hours=1)  # past the cut-off run's backoff
        updates = updates_until_settled(rpc)
        runs = [(r.status, r.error) for r in job_runs(database) if r.job_id == purchases.JOB]
    hold.release()

    assert runs[0] == ("ok", None)  # the run that sent the spend request's card to wait
    assert ("cut_off", "cut off after 30 minutes, the longest a run of it may take") in runs
    assert updates[-1]["status"] == "unknown"
    assert len(fills(fake_cloud_computer)) == 1


def test_no_card_number_or_security_code_reaches_the_model_the_database_logs_or_the_wire(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    wallet: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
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
    session_id, _ = propose(fake_openai, rpc)
    wallet.allow(wallet.only_spend_request().id)
    look(clock)
    updates_until_settled(rpc)
    fake_openai.reply("Booked.")
    rpc.submit(session_id, "Did it go through?")
    rpc.call("session.history", {"session_id": session_id})
    rpc.call("approval.list")

    assert fills(fake_cloud_computer)[0]["card"]["number"] == TEST_CARD_NUMBER
    assert fills(fake_cloud_computer)[0]["card"]["cvc"] == TEST_CARD_CVC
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
        assert not holds_test_card(words), place
