"""A Wake-up the hourly round starts lives beside the Wake-ups an app's change starts: it starts
after one working the thread its Open item names (the email thread the item's tools gave, however
the round typed what it read), and the round is refused a start while the Decision model's Wake-up
works the item it only guessed (.scratch/round-starts-wake-ups/spec.md, "One way a Wake-up
starts"; docs/adr/2026-11-15-one-run-per-open-item.md)."""

import time
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import open_items
from atlas.store.db import connect
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import (
    at,
    first_message,
    for_item,
    is_round,
    is_wake_up,
    outputs,
    start,
    wait_until,
    wake_ups,
)
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.waits import quiet_for


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over apps that can't tell Atlas of changes and standing checks; give it one,
    so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(yes={"buyer": 0.6})


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {
        "run_briefs": False,
        "own_work": {"rounds", "tidy_up"},
        "observe_sources": True,
        "decider": decision_model,
    }


def noticed(body: dict[str, Any]) -> bool:
    """The Wake-up an app's change started (the Decision model's), not one a round started."""
    return is_wake_up(body) and "A change Atlas noticed" in first_message(body)


def mail_item(account: str) -> str:
    """An Open item about the customer's email thread, as a chat's tools named it."""
    with closing(connect()) as database:
        return open_items.add(
            database,
            {
                "goal_key": "customer-po",
                "text": "The customer's pilot PO needs an invoice.",
                "done_when": "The invoice is sent.",
                "next": "Prepare the invoice.",
                "waiting_on": "user",
                "check_at": 4102444800,
                "source_refs": [
                    {
                        "source": "mail.thread",
                        "connection_id": account,
                        "resource": "customer-thread",
                    }
                ],
            },
            evidence="The customer asked for an invoice.",
            task_id="",
            now=time.time(),
        ).id


def an_email_wake_up(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> tuple[str, Hold]:
    """Google connected, and the customer's email on its thread started a Wake-up that is still
    working: the account and the hold on that Wake-up."""
    config.save_rep_timezone("UTC")
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 1)
    working = Hold()
    fake_openai.reply(working, "The PO is read.", when=noticed)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached. Please prepare the invoice.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    working.wait_reached()
    return account, working


def test_a_rounds_wake_up_starts_after_an_email_wake_up_working_its_items_thread(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account, working = an_email_wake_up(rpc, browser, fake_google, fake_openai, clock)
    item = mail_item(account)
    before = len(wake_ups())
    # What the round read, as it typed it: the message, not the thread its item names.
    read = {"connection_id": account, "product": "Gmail", "record": "message-the-round-read"}
    fake_openai.reply(
        start(item, "The customer is still waiting on the invoice.", read), when=is_round
    )
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started the PO's."}), when=is_round)
    fake_openai.reply("The invoice is prepared.", when=for_item(item))

    try:
        clock.now = at(9)
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 2)
        [held] = outputs(fake_openai)[:1]
        assert held["started"] is True and "starts once it ends" in held["waits"], held
        assert quiet_for(0.5, lambda: any(for_item(item)(body) for body in fake_openai.requests))
    finally:
        working.release()

    wait_until(lambda: any(for_item(item)(body) for body in fake_openai.requests))
    assert len(wake_ups()) == before + 1


def test_a_round_is_refused_while_the_decision_models_wake_up_works_the_item(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    decision_model: FakeTypeSafe,
) -> None:
    config.save_rep_timezone("UTC")
    with closing(connect()) as database:
        item = open_items.add(
            database,
            {
                "goal_key": "customer-po",
                "text": "The customer's pilot PO needs an invoice.",
                "done_when": "The invoice is sent.",
                "next": "Prepare the invoice.",
                "waiting_on": "user",
                "check_at": 4102444800,
            },
            evidence="The customer asked for an invoice.",
            task_id="",
            now=time.time(),
        ).id
    decision_model.item = item
    _, working = an_email_wake_up(rpc, browser, fake_google, fake_openai, clock)
    before = len(wake_ups())
    fake_openai.reply(start(item, "The customer is still waiting on the invoice."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "The PO's is in hand."}), when=is_round)

    try:
        clock.now = at(9)
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 2)
        [refused] = outputs(fake_openai)[:1]
        assert "already being worked on" in refused["error"]
    finally:
        working.release()
    time.sleep(0.5)
    assert len(wake_ups()) == before
