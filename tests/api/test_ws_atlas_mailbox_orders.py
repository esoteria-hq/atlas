"""Buying Atlas mailboxes holds up when things go wrong, at the engine's socket with the fake
Instantly and the movable clock."""

import time
from collections.abc import Callable
from contextlib import closing
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.approvals import sales_quotes
from atlas.connections.reach import Using
from atlas.integrations.blitz import KEY_NAME
from atlas.integrations.providers import Providers
from atlas.store import approvals as cards
from atlas.store.db import connect
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.sales_quotes import NOW, Json, charges, price_list, propose, receipt_update
from tests.api.slack_cards import decide
from tests.api.test_ws_atlas_mailboxes import (
    DOLLAR,
    FOR_SALE,
    MAILBOXES,
    ORDERS,
    give_workspace,
    looked,
    order_asks,
    orders_read,
    pay,
    read_orders,
)
from tests.fakes.clock import MovableClock
from tests.fakes.fake_blitz import KEY as BLITZ_KEY
from tests.fakes.fake_blitz import FakeBlitz
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, Hold
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def switched_on(monkeypatch: pytest.MonkeyPatch, fake_instantly: FakeInstantly) -> None:
    monkeypatch.setenv(KEY_NAME, BLITZ_KEY)
    price_list("0.2", mailboxes=True)
    give_workspace(fake_instantly)
    for domain, prefixes in FOR_SALE.items():
        fake_instantly.orders.pre_warmed(domain, prefixes)


WITH_ROOM = {**MAILBOXES, "lines": [{"step": "work_emails", "most": 1000}]}


def test_a_fault_after_the_order_is_placed_never_charges_it_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    rpc.call("rep.rename", {"name": "Dana Whitfield"})
    session_id, card = propose(fake_openai, rpc, WITH_ROOM, "Get me 6 mailboxes")
    fake_instantly.breaks("PATCH", "/api/v2/accounts/sam@reachacme.com")

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    clock.now += timedelta(seconds=61)
    receipt = receipt_update(rpc, card["id"])["body"]["quote"]["receipt"]

    assert len(order_asks(fake_instantly, simulation=False)) == 1
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert [(line["step"], line["found"], line["charged_micro_usd"]) for line in receipt["lines"]][
        1:
    ] == [("mailboxes", 6, 60 * DOLLAR), ("domains", 3, 45 * DOLLAR)]
    assert receipt["charged_micro_usd"] == 105 * DOLLAR
    assert len(rpc.call("atlas_mailbox.list")["mailboxes"]) == 6


def test_a_retry_refused_because_its_domains_are_sold_looks_again_for_the_order_it_placed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)
    fake_instantly.orders.lagging(4)
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    fake_instantly.recover("POST", ORDERS)

    looked(fake_instantly, clock, 3)
    held = rpc.call("balance.read")["held_micro_usd"]
    looked(fake_instantly, clock, 2)
    receipt = receipt_update(rpc, card["id"])["body"]["quote"]["receipt"]

    assert len(order_asks(fake_instantly, simulation=False)) == 2
    assert len(fake_instantly.orders.placed) == 1
    assert held == 105 * DOLLAR
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert [(line["found"], line["charged_micro_usd"]) for line in receipt["lines"]] == [
        (6, 60 * DOLLAR),
        (3, 45 * DOLLAR),
    ]
    assert len(rpc.call("atlas_mailbox.list")["mailboxes"]) == 6


def test_an_order_found_after_its_answer_was_lost_is_charged_at_its_quotes_price_check(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.orders.prices(account_month=8, domain_year=15)
    fake_instantly.cut_off("POST", ORDERS)

    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    looked(fake_instantly, clock)
    receipt = receipt_update(rpc, card["id"])["body"]["quote"]["receipt"]

    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert receipt["charged_micro_usd"] == 105 * DOLLAR


def test_a_quote_paid_as_the_engine_stopped_is_ordered_once_at_the_next_start(
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
    fake_blitz: FakeBlitz,
    clock: MovableClock,
) -> None:
    def engine() -> TestClient:
        providers = Providers(fake_instantly.provider())
        return rep_client(
            create_app(
                openai=fake_openai.client(),
                clock=clock,
                providers=providers,
                blitz=fake_blitz.client(),
            )
        )

    with engine() as client, client.websocket_connect("/ws") as socket:
        _, proposed = propose(fake_openai, Rpc(socket), MAILBOXES, "Get me 6 mailboxes")
    with closing(connect()) as database:
        waiting = cards.find_card(database, proposed["id"])
        assert waiting is not None
        paying = cards.start_sending(database, waiting.id, waiting.payload, now=NOW)
        assert paying is not None
        using = Using(database, Providers(fake_instantly.provider()), clock)
        assert sales_quotes.pay(paying, using).status == "sent"
    fake_instantly.requests.clear()

    with engine() as client, client.websocket_connect("/ws") as socket:
        read_orders(fake_instantly, 1)
        looked(fake_instantly, clock, 2)
        until(lambda: len(Rpc(socket).call("atlas_mailbox.list")["mailboxes"]) == 6)
        paid = charges(Rpc(socket))
    with engine() as client, client.websocket_connect("/ws") as socket:
        clock.now += timedelta(seconds=61)
        time.sleep(0.7)
        listed = Rpc(socket).call("atlas_mailbox.list")["mailboxes"]

    assert order_asks(fake_instantly, simulation=False) == [
        ["reachacme.com", "tryreach.com", "getreach.co"]
    ]
    assert paid == [60 * DOLLAR, 45 * DOLLAR]
    assert len(listed) == 6


def until(condition: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not condition():
        assert time.monotonic() < deadline, "it never came about"
        time.sleep(0.02)


def test_a_supplier_slow_to_answer_a_mailbox_look_never_holds_up_another_tasks_recovery(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    fake_instantly.recover("POST", ORDERS)
    slow = Hold()
    fake_instantly.hold("GET", ORDERS, slow)
    clock.now += timedelta(seconds=61)
    slow.wait_reached()

    lookups = {"who": "Two heads of sales", "lines": [{"step": "work_emails", "most": 2}]}
    other_session, other = propose(fake_openai, rpc, lookups, "Find their work emails")
    fake_openai.reply("Found them.")
    decide(rpc, other, "approve")
    until(lambda: finished(rpc, other_session))
    slow.release()

    assert finished(rpc, other_session)
    until(lambda: len(rpc.call("atlas_mailbox.list")["mailboxes"]) == 6)


def finished(rpc: Rpc, session_id: str) -> bool:
    listed = rpc.call("task.list", {"session_id": session_id})["tasks"]
    return any(task["status"] == "completed" for task in listed)


SLOWLY = timedelta(minutes=15, seconds=1)


def lost_and_asked_twice(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock, lag: int
) -> Json:
    session_id, card = propose(fake_openai, rpc, MAILBOXES, "Get me 6 mailboxes")
    fake_instantly.cut_off("POST", ORDERS)
    fake_instantly.orders.lagging(lag)
    pay(fake_openai, rpc, session_id, card, "Your mailboxes are on their way.")
    fake_instantly.recover("POST", ORDERS)
    looked(fake_instantly, clock, 6)
    return card


def test_an_order_listed_only_after_atlas_asked_twice_is_still_found_charged_and_settled(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    card = lost_and_asked_twice(fake_openai, rpc, fake_instantly, clock, lag=7)
    held = rpc.call("balance.read")["held_micro_usd"]
    before = orders_read(fake_instantly)
    clock.now += timedelta(seconds=61)
    time.sleep(1)
    a_minute_on = orders_read(fake_instantly) - before

    for _ in range(2):
        before = orders_read(fake_instantly)
        clock.now += SLOWLY
        read_orders(fake_instantly, before + 1)
    receipt = receipt_update(rpc, card["id"])["body"]["quote"]["receipt"]

    assert (held, a_minute_on) == (105 * DOLLAR, 0)
    assert len(order_asks(fake_instantly, simulation=False)) == 2
    assert charges(rpc) == [60 * DOLLAR, 45 * DOLLAR]
    assert [(line["found"], line["charged_micro_usd"]) for line in receipt["lines"]] == [
        (6, 60 * DOLLAR),
        (3, 45 * DOLLAR),
    ]
    assert len(rpc.call("atlas_mailbox.list")["mailboxes"]) == 6


def test_an_order_never_listed_is_given_up_a_day_on_and_what_was_set_aside_goes_back(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_instantly: FakeInstantly, clock: MovableClock
) -> None:
    card = lost_and_asked_twice(fake_openai, rpc, fake_instantly, clock, lag=1_000)
    held = rpc.call("balance.read")["held_micro_usd"]

    before = orders_read(fake_instantly)
    clock.now += timedelta(days=1)
    read_orders(fake_instantly, before + 1)
    receipt = receipt_update(rpc, card["id"])["body"]["quote"]["receipt"]

    assert held == 105 * DOLLAR
    assert charges(rpc) == []
    assert receipt["charged_micro_usd"] == 0
    assert rpc.call("balance.read")["held_micro_usd"] == 0
    assert rpc.call("atlas_mailbox.list")["mailboxes"] == []
