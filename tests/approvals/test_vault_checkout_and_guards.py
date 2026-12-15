"""Unit and integration tests for Vault checkout execution, 24h TTL, and pre-capture guards."""

from __future__ import annotations

import asyncio
import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import SecretStr

from atlas.approvals import carrying, purchases, vault_purchases
from atlas.connections.reach import Using
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_types import Page
from atlas.integrations.providers import Providers
from atlas.memory.store import MemoryStore
from atlas.store import approvals, vault
from atlas.store.db import connect
from atlas.tools import finance_buy
from atlas.tools.registry import RunContext, ServiceContext, ToolContext
from atlas.vault_entries import PaymentCardDetails
from tests.fakes.fake_cloud_computer import FakeCloudComputer

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
NOW = 1_800_000_000.0
CHECKOUT_URL = "https://fellowproducts.example/checkout"


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_HOME", str(tmp_path))
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        connection.execute(
            "INSERT INTO sessions (id, source, model, started_at, last_activity_at)"
            " VALUES ('sess-vault-buy', 'chat', 'gpt-5', 1.0, 1.0),"
            " ('sess-vault-only', 'chat', 'gpt-5', 1.0, 1.0)"
        )
        connection.commit()
        yield connection


def _save_card(
    database: sqlite3.Connection,
    *,
    number: str = "4242424242424242",
    wallet_kind: Any = "card",
    nickname: str = "Coffee Visa",
    now: float = NOW,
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
            wallet_kind=wallet_kind,
            nickname=nickname,
            hint="Use at Fellow and Northwind",
        ),
        now=now,
    )


def _purchase_card(
    database: sqlite3.Connection,
    entry: vault.VaultEntry,
    *,
    amount_minor: int = 19500,
    display: str = "$195.00",
    accepted_brands: list[str] | None = None,
    expires_at: float = NOW + purchases.CHECKOUT_TTL_SECONDS,
) -> approvals.Card:
    shown = purchases.vault_card_shown(entry)
    details = entry.details
    assert isinstance(details, PaymentCardDetails)
    provider = purchases.vault_provider(details)
    payload: dict[str, Any] = {
        "provider": provider,
        "app": "Shop Pay" if provider == purchases.SHOP_PAY else "Vault",
        "item": "Fellow Stagg EKG Kettle",
        "merchant": "Fellow",
        "merchant_url": "https://fellowproducts.example",
        "merchant_country": "US",
        "amount": {"amount_minor": amount_minor, "currency": "USD", "display": display},
        "line_items": [
            {
                "name": "Fellow Stagg EKG Kettle",
                "quantity": 1,
                "unit_amount": {
                    "amount_minor": amount_minor,
                    "currency": "USD",
                    "display": display,
                },
            }
        ],
        "card": shown,
        "pay_with": [details.display_label()],
        "expires_at": expires_at,
        "price_verified_at": NOW,
        "checkout": {
            "url": CHECKOUT_URL,
            "title": "Fellow Checkout",
            "button": "Pay now",
            "pay_button": 7,
            "evidence": "ev-checkout-7",
            "task_id": None,
            "epoch": 1,
        },
        "test": False,
    }
    if accepted_brands is not None:
        payload["accepted_brands"] = accepted_brands
    return approvals.create_card(
        database,
        session_id="sess-vault-buy",
        tool_call_id="call-buy-1",
        connection_id=None,
        account=details.display_label(),
        kind="finance.buy",
        payload=payload,
        summary=purchases.summary(payload),
        now=NOW,
    )


def _using(database: sqlite3.Connection, computer: FakeCloudComputer, *, now: float = NOW) -> Using:
    return Using(
        database=database,
        providers=Providers(),
        cloud_computer=computer.client(),
        clock=lambda: datetime.fromtimestamp(now, tz=UTC),
    )


def test_vault_checkout_fills_with_billing_and_allows_price_drop(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database, wallet_kind="shop_pay", nickname="Northwind Shop")
    card = _purchase_card(database, entry, accepted_brands=["visa", "mastercard"])
    approved = approvals.start_sending(database, card.id, card.payload, now=NOW + 1, by="pressed")
    assert approved is not None

    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Fellow Checkout", snapshot="Order Total $175.00\n[7] Pay now")
    fake.checkout = CheckoutResult(
        "confirmed",
        "Paid at Fellow",
        page=Page(CHECKOUT_URL, "Confirmed", "Order number FLW-9041 confirmed for $175.00"),
    )

    paid = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert "Shop Pay (card ending 4242)" in paid.outcome["said"]
    paths = fake.paths()
    assert paths == ["/browser/snapshot", "/browser/fill-and-pay"]
    fill = next(req.body for req in fake.requests if req.path == "/browser/fill-and-pay")
    assert fill["card"]["number"] == "4242424242424242"
    assert fill["card"]["cvc"] == "842"
    assert fill["card"]["billing_address"]["postal_code"] == "94107"
    assert fill["card"]["billing_address"]["country"] == "US"
    assert "4242424242424242" not in json.dumps(paid.outcome)


def test_vault_checkout_refuses_unaccepted_card_brand_before_pay(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database, number="378282246310005", nickname="Amex Gold")
    card = _purchase_card(database, entry, accepted_brands=["Visa", "Mastercard"])
    approved = approvals.start_sending(database, card.id, card.payload, now=NOW + 1, by="pressed")
    assert approved is not None

    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Fellow Checkout", snapshot="Total $195.00\n[7] Pay now")

    paid = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))

    assert paid.status == "failed"
    assert paid.problem is not None
    assert "American Express" in paid.problem
    assert "Visa, Mastercard" in paid.problem
    assert fake.paths() == []


@pytest.mark.parametrize(
    ("snapshot", "expected_phrase"),
    [
        ("Total $229.00\n[7] Pay now", "$195.00 to $229.00"),
        ("Total €195.00 EUR\n[7] Pay now", "USD to EUR"),
    ],
)
def test_vault_checkout_blocks_live_price_drift_and_currency_change(
    database: sqlite3.Connection, snapshot: str, expected_phrase: str
) -> None:
    entry = _save_card(database)
    card = _purchase_card(database, entry)
    approved = approvals.start_sending(database, card.id, card.payload, now=NOW + 1, by="pressed")
    assert approved is not None

    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Fellow Checkout", snapshot=snapshot)

    paid = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))

    assert paid.status == "failed"
    assert paid.problem is not None
    assert expected_phrase in paid.problem
    assert fake.paths() == ["/browser/snapshot"]


def test_vault_checkout_enforces_24h_expiry_and_surfaces_decline_or_mismatch(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    card = _purchase_card(database, entry)
    purchases.check_not_expired(card, NOW + purchases.CHECKOUT_TTL_SECONDS - 1)
    with pytest.raises(purchases.PurchaseExpired):
        purchases.check_not_expired(card, NOW + purchases.CHECKOUT_TTL_SECONDS)

    approved = approvals.start_sending(database, card.id, card.payload, now=NOW + 1, by="pressed")
    assert approved is not None
    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Fellow Checkout", snapshot="Total $195.00\n[7] Pay now")

    expired = asyncio.run(
        vault_purchases.execute(
            approved, _using(database, fake, now=NOW + purchases.CHECKOUT_TTL_SECONDS), database
        )
    )
    assert expired.status == "failed"
    assert expired.problem is not None
    assert "24 hours" in expired.problem
    assert fake.paths() == []

    fake.checkout = CheckoutResult("declined", "Insufficient funds")
    declined = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))
    assert declined.status == "failed"
    assert declined.problem is not None
    assert "Insufficient funds" in declined.problem

    fake.checkout = CheckoutResult(
        "confirmed",
        "Done",
        page=Page(CHECKOUT_URL, "Receipt", "Total charged: $210.00"),
    )
    mismatched = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))
    assert mismatched.status == "sent"
    assert mismatched.outcome is not None
    assert mismatched.outcome["total_mismatch"] is True
    assert "$210.00" in mismatched.outcome["said"]

    fake.breaks_on("/browser/snapshot", TimeoutError("Timed out"))
    no_live = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))
    assert no_live.status == "failed"

    vault.delete(database, entry.id)
    deleted = asyncio.run(vault_purchases.execute(approved, _using(database, fake), database))
    assert deleted.status == "failed"
    assert deleted.problem is not None
    assert "no longer in your Vault" in deleted.problem


def test_carrying_routes_vault_purchase_with_no_connection_id(
    database: sqlite3.Connection,
) -> None:
    entry = _save_card(database)
    card = _purchase_card(database, entry)
    assert card.connection_id is None
    approved = approvals.start_sending(database, card.id, card.payload, now=NOW + 1, by="pressed")
    assert approved is not None

    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Fellow Checkout", snapshot="Total $195.00\n[7] Pay now")
    fake.checkout = CheckoutResult("confirmed", "Order placed")
    devices = cast(Devices, object())

    async def _run() -> approvals.Card:
        return await carrying.carrying("finance.buy").route(
            approved, _using(database, fake), devices
        )

    finished = asyncio.run(_run())
    assert finished.status == "sent"


def test_finance_buy_works_with_vault_only_and_no_connected_finance_app(
    database: sqlite3.Connection,
) -> None:
    visa = _save_card(
        database, number="4242424242424242", wallet_kind="card", nickname="Breville Visa"
    )
    shop = _save_card(
        database,
        number="5555555555554444",
        wallet_kind="shop_pay",
        nickname="Hoka Shop Pay",
        now=NOW + 1,
    )
    fake = FakeCloudComputer()
    fake.showing(CHECKOUT_URL, title="Checkout", snapshot="Total $140.00\n[4] Pay now")

    ctx = ToolContext(
        session_id="sess-vault-only",
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
        run_state=RunContext(trigger="chat", tool_call_id="call-vault-only"),
        services=ServiceContext(cloud_computer=fake.client()),
    )
    raw = asyncio.run(
        finance_buy.finance_buy(
            {
                "item": "Hoka Clifton 9",
                "amount": "140.00",
                "currency": "USD",
                "merchant": "Hoka",
                "merchant_url": "https://hoka.example",
                "pay_button": 4,
                "pay_with": "Hoka Shop Pay",
                "ship_to": "Sam Rivera, 742 Market St",
                "return_policy": "30-day free returns",
                "promo_note": "SAVE20 applied",
                "savings_display": "Saved $20.00",
                "gift_note": "No gift receipt",
                "accepted_brands": ["Visa", "Mastercard"],
                "buy_then_ceiling": "Buy under $150",
                "place_in_approvals": True,
                "category": "save",
            },
            ctx,
        )
    )
    result = json.loads(raw)
    assert "error" not in result, result
    card = approvals.find_card(database, result["approval_id"])
    assert card is not None
    assert card.connection_id is None
    assert card.payload["provider"] == "shop_pay"
    assert card.payload["expires_at"] == NOW + 86400.0
    assert card.payload["price_verified_at"] == NOW
    assert card.payload["ship_to"] == "Sam Rivera, 742 Market St"
    assert card.payload["savings_display"] == "Saved $20.00"
    assert card.payload["accepted_brands"] == ["Visa", "Mastercard"]
    assert card.payload["category"] == "save"
    options = card.payload["wallet_options"]
    assert [opt["id"] for opt in options] == [f"vault:{visa.id}", f"vault:{shop.id}"]
    assert [opt["selected"] for opt in options] == [False, True]
