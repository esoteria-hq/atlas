"""Tests for checkout double-pay protection and structured hand-back causes."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from atlas.approvals import (
    approvals as approvals_mod,
)
from atlas.approvals import (
    checkouts,
    link_purchases,
    purchases,
    spend_approval,
    vault_purchases,
)
from atlas.approvals.card_refusals import CardRefused
from atlas.approvals.purchases import StoreOrderQuery, UnconfirmedStoreOrder
from atlas.approvals.spend_approval import CheckoutHandedBack, PasskeyAssertion
from atlas.connections.reach import Using
from atlas.integrations.cloud_computer_checkout import (
    HANDED_BACK_EXPLANATIONS,
    CheckoutResult,
    HandedBackCause,
    OneTimeCard,
)
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import Tokens, save_tokens
from atlas.memory.store import MemoryStore
from atlas.store import action_reviews, approvals, connections, passkeys, sessions, tasks, vault
from atlas.store.db import connect
from atlas.tools import finance_buy
from atlas.tools.registry import RunContext, ServiceContext, ToolContext
from atlas.vault_entries import PaymentCardDetails
from tests.api.finance_chat import switch_finance
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_link import FakeLink, LinkCard, LinkUser
from tests.fakes.fake_passkey import FakePasskey

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0
FELLOW_URL = "https://fellowproducts.example"
FELLOW_CHECKOUT = "https://fellowproducts.example/checkout"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        for sid in ("sess-a", "sess-b", "sess-child"):
            sessions.create_session(connection, sid, source="chat", model="gpt-5", now=1.0)
        yield connection


def _save_card(
    database: sqlite3.Connection,
    *,
    number: str = "4242424242424242",
    nickname: str = "Coffee Visa",
) -> vault.VaultEntry:
    return vault.save_payment_card(
        database,
        PaymentCardDetails(
            number=SecretStr(number),
            cvc=SecretStr("842"),
            expiry_month=9,
            expiry_year=2029,
            cardholder_name="Sam Rivera",
            billing_postal_code="94107",
            billing_country="US",
            wallet_kind="card",
            nickname=nickname,
        ),
        now=NOW,
    )


def _purchase_payload(
    entry: vault.VaultEntry,
    *,
    merchant: str = "Fellow",
    merchant_url: str = FELLOW_URL,
    checkout_url: str = FELLOW_CHECKOUT,
    item: str = "Fellow Stagg EKG Kettle",
    amount_minor: int = 19500,
    display: str = "$195.00",
    ship_to: str | None = None,
    accepted_brands: list[str] | None = None,
    task_id: str | None = None,
) -> dict[str, Any]:
    details = entry.details
    assert isinstance(details, PaymentCardDetails)
    payload: dict[str, Any] = {
        "provider": "vault_card",
        "app": "Vault",
        "item": item,
        "merchant": merchant,
        "merchant_url": merchant_url,
        "merchant_country": "US",
        "amount": {"amount_minor": amount_minor, "currency": "USD", "display": display},
        "line_items": [
            {
                "name": item,
                "quantity": 1,
                "unit_amount": {
                    "amount_minor": amount_minor,
                    "currency": "USD",
                    "display": display,
                },
            }
        ],
        "card": purchases.vault_card_shown(entry),
        "pay_with": [details.display_label()],
        "expires_at": NOW + purchases.CHECKOUT_TTL_SECONDS,
        "price_verified_at": NOW,
        "checkout": {
            "url": checkout_url,
            "title": f"{merchant} Checkout",
            "button": "Pay now",
            "pay_button": 7,
            "evidence": "ev-7",
            "task_id": task_id,
            "epoch": 1,
        },
        "test": False,
    }
    if ship_to is not None:
        payload["ship_to"] = ship_to
    if accepted_brands is not None:
        payload["accepted_brands"] = accepted_brands
    return payload


def _make_card(
    database: sqlite3.Connection,
    entry: vault.VaultEntry,
    *,
    session_id: str = "sess-a",
    status: str = "pending",
    merchant: str = "Fellow",
    merchant_url: str = FELLOW_URL,
    checkout_url: str = FELLOW_CHECKOUT,
    item: str = "Fellow Stagg EKG Kettle",
    amount_minor: int = 19500,
    display: str = "$195.00",
    ship_to: str | None = None,
    accepted_brands: list[str] | None = None,
    task: tasks.Task | None = None,
) -> approvals.Card:
    payload = _purchase_payload(
        entry,
        merchant=merchant,
        merchant_url=merchant_url,
        checkout_url=checkout_url,
        item=item,
        amount_minor=amount_minor,
        display=display,
        ship_to=ship_to,
        accepted_brands=accepted_brands,
        task_id=task.id if task is not None else None,
    )
    details = entry.details
    assert isinstance(details, PaymentCardDetails)
    card = approvals.create_card(
        database,
        session_id=session_id,
        tool_call_id="call-buy",
        connection_id=None,
        account=details.display_label(),
        kind="finance.buy",
        payload=payload,
        summary=purchases.summary(payload),
        now=NOW,
    )
    if task is not None:
        action_reviews.bind(database, card.id, task)
    if status == "dismissed":
        ended = approvals.dismiss(database, card.id, now=NOW + 1, by="pressed")
        assert ended is not None
        return ended
    if status in ("sending", "sent", "failed", "unknown"):
        sending = approvals.start_sending(database, card.id, payload, now=NOW + 1, by="pressed")
        assert sending is not None
        if status == "sending":
            return sending
        ended = approvals.finish(
            database,
            card.id,
            status,
            problem=purchases.UNKNOWN_VAULT_PURCHASE if status == "unknown" else "Done",
        )
        assert ended is not None
        return ended
    return card


def _using(
    database: sqlite3.Connection,
    computer: FakeCloudComputer | None,
    *,
    now: float = NOW,
) -> Using:
    return Using(
        database=database,
        providers=Providers(),
        cloud_computer=computer.client() if computer is not None else None,
        clock=lambda: datetime.fromtimestamp(now, tz=UTC),
    )


def _one_time() -> OneTimeCard:
    return OneTimeCard(
        number="4242424242424242",
        expiry_month=9,
        expiry_year=2029,
        cvc="842",
        name="Sam Rivera",
    )


def test_unconfirmed_order_blocks_same_store_across_subdomains_with_blocked_summary(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    prior = _make_card(database, entry, status="unknown")

    found = purchases.unconfirmed_store_order(
        database,
        StoreOrderQuery(
            session_id="sess-a",
            merchant="Fellow Products",
            merchant_url="https://www.fellowproducts.example/shop",
            checkout_url="https://checkout.fellowproducts.example/pay",
        ),
    )
    assert isinstance(found, UnconfirmedStoreOrder)
    assert found.card_id == prior.id
    assert found.store_key == "fellowproducts.example"
    assert found.amount_display == "$195.00"
    assert found.lines == ("1 x Fellow Stagg EKG Kettle ($195.00)",)

    blocked = purchases.double_pay_blocked(found)
    assert blocked.startswith("Status: blocked")
    assert "Fellow Stagg EKG Kettle" in blocked
    assert "$195.00" in blocked
    assert FELLOW_URL in blocked
    assert FELLOW_CHECKOUT in blocked
    assert "—" not in blocked and "!" not in blocked

    fake = FakeCloudComputer()
    fake.showing(FELLOW_CHECKOUT, title="Checkout", snapshot="Order Total $195.00\n[7] Pay now")
    ctx = ToolContext(
        session_id="sess-a",
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        run_state=RunContext(trigger="chat", tool_call_id="call-buy-2"),
        services=ServiceContext(cloud_computer=fake.client()),
    )
    raw = asyncio.run(
        finance_buy.finance_buy(
            {
                "item": "Fellow Stagg EKG Kettle",
                "amount": "195.00",
                "currency": "USD",
                "merchant": "Fellow",
                "merchant_url": "https://checkout.fellowproducts.example",
                "pay_button": 7,
            },
            ctx,
        )
    )
    result = json.loads(raw)
    assert "error" in result
    assert "Status: blocked" in result["error"]
    assert "Fellow Stagg EKG Kettle" in result["error"]
    assert "$195.00" in result["error"]
    assert fake.paths() == []
    assert len(approvals.cards_of_session(database, "sess-a")) == 1


@pytest.mark.parametrize("prior_status", ["sent", "failed", "dismissed", "pending"])
def test_confirmed_declined_cancelled_or_pending_orders_do_not_block_same_store(
    database: sqlite3.Connection, prior_status: str
) -> None:
    entry = _save_card(database)
    _make_card(database, entry, status=prior_status)

    found = purchases.unconfirmed_store_order(
        database,
        StoreOrderQuery(session_id="sess-a", merchant="Fellow", merchant_url=FELLOW_URL),
    )
    assert found is None


def test_different_store_or_session_or_settled_unknown_does_not_block(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    prior = _make_card(
        database,
        entry,
        status="unknown",
        merchant="Shop A",
        merchant_url="https://shop-a.myshopify.com",
        checkout_url="https://shop-a.myshopify.com/checkout",
    )

    assert (
        purchases.unconfirmed_store_order(
            database,
            StoreOrderQuery(
                session_id="sess-a",
                merchant="Shop B",
                merchant_url="https://shop-b.myshopify.com",
            ),
        )
        is None
    )
    assert (
        purchases.unconfirmed_store_order(
            database,
            StoreOrderQuery(
                session_id="sess-b",
                merchant="Shop A",
                merchant_url="https://shop-a.myshopify.com",
            ),
        )
        is None
    )

    approvals.settle_unknown(database, prior.id, "failed", said="Merchant confirmed no charge.")
    assert (
        purchases.unconfirmed_store_order(
            database,
            StoreOrderQuery(
                session_id="sess-a",
                merchant="Shop A",
                merchant_url="https://shop-a.myshopify.com",
            ),
        )
        is None
    )


def test_unconfirmed_subagent_order_blocks_parent_task_at_same_store(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    msg_id = sessions.add_message(
        database, "sess-a", sessions.Message("user", "Buy kettle"), now=NOW
    )
    parent = tasks.begin(
        database,
        session_id="sess-a",
        message_id=msg_id,
        instruction="Buy kettle",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    child_msg = sessions.add_message(
        database, "sess-child", sessions.Message("user", "Checkout"), now=NOW
    )
    child = tasks.begin(
        database,
        session_id="sess-child",
        message_id=child_msg,
        instruction="Checkout",
        trigger="subagent",
        toolset="computerUse",
        owner="runner",
        now=NOW,
        parent_id=parent.id,
    )
    prior = _make_card(database, entry, session_id="sess-child", status="unknown", task=child)

    found = purchases.unconfirmed_store_order(
        database,
        StoreOrderQuery(
            session_id="sess-a",
            merchant="Fellow",
            merchant_url=FELLOW_URL,
            task_id=parent.id,
        ),
    )
    assert found is not None
    assert found.card_id == prior.id


def test_spend_approval_and_execution_block_second_card_when_earlier_order_unknown(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    _make_card(database, entry, status="unknown")
    second = _make_card(database, entry, status="pending", item="Fellow Grinder")

    pk = FakePasskey("device-guard")
    passkeys.register(database, pk.device_id, base64.b64decode(pk.public_key), "es256", now=1.0)

    with pytest.raises(CardRefused) as challenge_err:
        spend_approval.challenge(database, second, second.payload, device_id=pk.device_id, now=NOW)
    assert "Status: blocked" in str(challenge_err.value)

    with pytest.raises(CardRefused) as check_err:
        spend_approval.check(
            database,
            second,
            second.payload,
            PasskeyAssertion("ch-1", b"sig"),
            by="pressed",
            now=NOW,
        )
    assert "Status: blocked" in str(check_err.value)

    sending_second = approvals.start_sending(
        database, second.id, second.payload, now=NOW + 2, by="pressed"
    )
    assert sending_second is not None

    fake = FakeCloudComputer()
    fake.showing(FELLOW_CHECKOUT, title="Checkout", snapshot="Order Total $195.00\n[7] Pay now")

    vault_res = asyncio.run(
        vault_purchases.execute(sending_second, _using(database, fake), database)
    )
    assert vault_res.status == "failed"
    assert vault_res.problem is not None and "Status: blocked" in vault_res.problem
    assert fake.paths() == []

    checkout_res = asyncio.run(
        checkouts.pay(
            sending_second,
            fake.client(),
            _one_time(),
            valid_until="",
            database=database,
        )
    )
    assert checkout_res.status == "failed"
    assert checkout_res.problem is not None and "Status: blocked" in checkout_res.problem
    assert fake.paths() == []


def test_vault_checkout_emits_structured_handed_back_causes_and_plain_explanations(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    card = _make_card(
        database,
        entry,
        status="sending",
        ship_to="Sam Rivera, 742 Market St, San Francisco, CA 94107",
        accepted_brands=["Mastercard"],
    )

    fake = FakeCloudComputer()
    fake.showing(FELLOW_CHECKOUT, title="Fellow Checkout", snapshot="Order Total $195.00")
    brand_fail = asyncio.run(vault_purchases.execute(card, _using(database, fake), database))
    assert brand_fail.status == "failed"
    assert brand_fail.handed_back_cause == "card_details"
    assert brand_fail.outcome is not None
    assert brand_fail.outcome["handed_back_cause"] == "card_details"
    assert brand_fail.outcome["handed_back_reason"] == HANDED_BACK_EXPLANATIONS["card_details"]

    card2 = _make_card(
        database,
        entry,
        status="sending",
        ship_to="Sam Rivera, 742 Market St, San Francisco, CA 94107",
    )
    approvals.finish(database, card.id, "failed", problem="Brand refused")
    fake.showing(
        "https://otherstore.example/checkout",
        title="Other",
        snapshot="Order Total $195.00",
    )
    store_fail = asyncio.run(vault_purchases.execute(card2, _using(database, fake), database))
    assert store_fail.status == "failed"
    assert store_fail.handed_back_cause == "store"
    assert store_fail.problem is not None
    assert HANDED_BACK_EXPLANATIONS["store"] in store_fail.problem
    assert fake.paths() == ["/browser/snapshot"]

    fake2 = FakeCloudComputer()
    fake2.showing(FELLOW_CHECKOUT, title="Fellow Checkout", snapshot="Order Total $220.00")
    total_fail = asyncio.run(vault_purchases.execute(card2, _using(database, fake2), database))
    assert total_fail.handed_back_cause == "checkout_total"
    assert total_fail.problem is not None
    assert HANDED_BACK_EXPLANATIONS["checkout_total"] in total_fail.problem

    fake3 = FakeCloudComputer()
    fake3.showing(
        FELLOW_CHECKOUT,
        title="Fellow Checkout",
        snapshot="Ship to: Alex Chen, 999 Elm Ave, Austin, TX 78701\nOrder Total $195.00",
    )
    addr_fail = asyncio.run(vault_purchases.execute(card2, _using(database, fake3), database))
    assert addr_fail.handed_back_cause == "checkout_address"
    assert addr_fail.problem is not None
    assert HANDED_BACK_EXPLANATIONS["checkout_address"] in addr_fail.problem

    fake4 = FakeCloudComputer()
    fake4.showing(
        FELLOW_CHECKOUT,
        title="Fellow Checkout",
        snapshot=(
            "Ship to: Sam Rivera, 742 Market St, San Francisco, CA 94107\n"
            "Fellow Stagg EKG Kettle $230.00\n"
            "Order Total $195.00"
        ),
    )
    item_fail = asyncio.run(vault_purchases.execute(card2, _using(database, fake4), database))
    assert item_fail.handed_back_cause == "checkout_item"
    assert item_fail.problem is not None
    assert HANDED_BACK_EXPLANATIONS["checkout_item"] in item_fail.problem

    no_cc = asyncio.run(vault_purchases.execute(card2, _using(database, None), database))
    assert no_cc.handed_back_cause == "other"
    assert no_cc.outcome is not None
    assert no_cc.outcome["handed_back_reason"] == HANDED_BACK_EXPLANATIONS["other"]

    msg_id = sessions.add_message(database, "sess-a", sessions.Message("user", "Buy"), now=NOW)
    task = tasks.begin(
        database,
        session_id="sess-a",
        message_id=msg_id,
        instruction="Buy",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )
    action_reviews.bind(database, card2.id, task)
    tasks.stop(database, task.id, now=NOW + 5)
    auth_fail = asyncio.run(vault_purchases.execute(card2, _using(database, fake2), database))
    assert auth_fail.handed_back_cause == "setting_changed"
    assert auth_fail.problem is not None
    assert HANDED_BACK_EXPLANATIONS["setting_changed"] in auth_fail.problem


def test_checkouts_take_over_and_spend_approval_record_handed_back_cause(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    card = _make_card(database, entry, status="sending")

    fake = FakeCloudComputer()
    fake.checkout = CheckoutResult(
        "take_over", "The card fields are in a frame Atlas can't type into."
    )
    paid = asyncio.run(
        checkouts.pay(card, fake.client(), _one_time(), valid_until="", database=database)
    )
    assert paid.status == "failed"
    assert paid.handed_back_cause == "card_details"
    assert paid.outcome == {
        "take_over": True,
        "handed_back_cause": "card_details",
        "handed_back_reason": HANDED_BACK_EXPLANATIONS["card_details"],
    }

    fake.checkout = CheckoutResult("take_over", "A site popup blocked the button.")
    paid_other = asyncio.run(
        checkouts.pay(card, fake.client(), _one_time(), valid_until="", database=database)
    )
    assert paid_other.handed_back_cause == "other"
    assert paid_other.outcome is not None
    assert paid_other.outcome["handed_back_reason"] == HANDED_BACK_EXPLANATIONS["other"]

    approvals.finish(database, card.id, "failed", problem="Done")
    pending = _make_card(database, entry, status="pending")
    with pytest.raises(CheckoutHandedBack) as auto_err:
        approvals_mod.approve(database, pending.id, {}, now=NOW, by=None)
    assert auto_err.value.handed_back_cause == "setting_changed"
    assert auto_err.value.handed_back_reason == HANDED_BACK_EXPLANATIONS["setting_changed"]
    assert spend_approval.handed_back_cause_of(auto_err.value) == "setting_changed"

    for cause in HANDED_BACK_EXPLANATIONS:
        typed_cause: HandedBackCause = cause
        err = spend_approval.hand_back_for_checkout(typed_cause)
        assert isinstance(err, CardRefused)
        assert spend_approval.handed_back_cause_of(err) == typed_cause
        assert HANDED_BACK_EXPLANATIONS[typed_cause] in str(err)


def test_link_follow_cancels_when_earlier_store_order_is_unknown(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    _make_card(database, entry, status="unknown")

    link_payload: dict[str, Any] = {
        "provider": "link",
        "app": "Link",
        "item": "Fellow Kettle",
        "merchant": "Fellow",
        "merchant_url": FELLOW_URL,
        "merchant_country": "US",
        "amount": {"amount_minor": 19500, "currency": "USD", "display": "$195.00"},
        "line_items": [
            {
                "name": "Fellow Kettle",
                "quantity": 1,
                "unit_amount": {"amount_minor": 19500, "currency": "USD", "display": "$195.00"},
            }
        ],
        "card": {"id": "csmrpd_visa", "brand": "Visa", "last4": "4242"},
        "pay_with": ["Visa ending 4242"],
        "checkout": {
            "url": FELLOW_CHECKOUT,
            "title": "Fellow Checkout",
            "button": "Pay now",
            "pay_button": 7,
            "evidence": "ev-7",
            "task_id": None,
            "epoch": 1,
        },
        "spend_request": "sr_test_1",
        "link_status": "requires_action",
        "test": False,
    }
    card = approvals.create_card(
        database,
        session_id="sess-a",
        tool_call_id="call-link-2",
        connection_id=None,
        account="maya@acme.com",
        kind="finance.buy",
        payload=link_payload,
        summary=purchases.summary(link_payload),
        now=NOW + 10,
    )
    published: list[approvals.Card] = []
    counts = asyncio.run(link_purchases.follow(_using(database, None), published.append))
    assert counts["ended"] == 1
    assert published and published[-1].id == card.id
    assert published[-1].status == "failed"
    assert published[-1].outcome is not None
    assert published[-1].outcome["handed_back_cause"] == "setting_changed"
    assert (
        published[-1].outcome["handed_back_reason"] == HANDED_BACK_EXPLANATIONS["setting_changed"]
    )


def test_link_approved_spend_request_is_cancelled_without_paying_when_prior_order_unknown(
    database: sqlite3.Connection,
) -> None:
    switch_finance(link=True)
    entry = _save_card(database)
    _make_card(database, entry, status="unknown")

    def clock() -> datetime:
        return datetime.fromtimestamp(NOW, tz=UTC)

    fake_link = FakeLink(clock)
    visa = LinkCard("csmrpd_visa", "visa", "4242", nickname="Work Visa", is_default=True)
    maya = LinkUser("lnkusr_maya", "maya@acme.com", "Maya Patel", cards=(visa,))
    fake_link.add_user(maya)
    scopes = ("payment_methods.agentic", "userinfo:read")
    tokens = Tokens("liwltoken_test", "refresh_test", NOW + 3600, scopes)
    fake_link.signed_in(maya, tokens)
    fake_link.holds("sr_double_pay", maya, {"amount": 19500, "currency": "usd"})
    fake_link.allow("sr_double_pay")

    conn = connections.save_connection(
        database,
        provider="link",
        address=maya.email,
        name=maya.name,
        scopes=scopes,
        now=NOW,
    )
    save_tokens(conn.id, tokens)
    link_payload: dict[str, Any] = {
        "provider": "link",
        "app": "Link",
        "item": "Fellow Kettle",
        "merchant": "Fellow",
        "merchant_url": FELLOW_URL,
        "merchant_country": "US",
        "amount": {"amount_minor": 19500, "currency": "USD", "display": "$195.00"},
        "line_items": [
            {
                "name": "Fellow Kettle",
                "quantity": 1,
                "unit_amount": {"amount_minor": 19500, "currency": "USD", "display": "$195.00"},
            }
        ],
        "card": {"id": "csmrpd_visa", "brand": "Visa", "last4": "4242"},
        "pay_with": ["Visa ending 4242"],
        "checkout": {
            "url": FELLOW_CHECKOUT,
            "title": "Fellow Checkout",
            "button": "Pay now",
            "pay_button": 7,
            "evidence": "ev-7",
            "task_id": None,
            "epoch": 1,
        },
        "spend_request": "sr_double_pay",
        "link_status": "pending_approval",
        "test": False,
    }
    card = approvals.create_card(
        database,
        session_id="sess-a",
        tool_call_id="call-link-approved",
        connection_id=conn.id,
        account=maya.email,
        kind="finance.buy",
        payload=link_payload,
        summary=purchases.summary(link_payload),
        now=NOW + 10,
    )
    fake_cc = FakeCloudComputer()
    using = Using(
        database=database,
        providers=Providers(fake_link.provider()),
        cloud_computer=fake_cc.client(),
        clock=clock,
    )
    published: list[approvals.Card] = []
    counts = asyncio.run(link_purchases.follow(using, published.append))

    assert counts["ended"] == 1
    assert counts["paid"] == 0
    assert published and published[-1].id == card.id
    assert published[-1].status == "failed"
    assert published[-1].problem is not None and "Status: blocked" in published[-1].problem
    assert fake_link.spend_requests["sr_double_pay"].status == "canceled"
    assert fake_cc.paths() == []
