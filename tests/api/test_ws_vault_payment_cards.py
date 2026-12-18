"""WebSocket API tests for Vault payment cards, multi-wallet switching, 24h TTL, and passkeys."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.rpc import RpcErrorCode
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_types import Page
from tests.api.cloud_computers import name_cloud_computer
from tests.api.finance_chat import connect as connect_ramp
from tests.api.finance_chat import switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, decide, updates_until_settled
from tests.fakes.clock import MovableClock
from tests.fakes.fake_cloud_computer import FakeCloudComputer
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_link import FakeLink, LinkCard, LinkUser
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_passkey import FakePasskey
from tests.fakes.fake_ramp import FakeRamp, fund

type Json = dict[str, Any]

KEY = base64.urlsafe_b64encode(bytes(range(1, 33))).decode()
SAM = FinanceUser("ru-sam", "sam@northwind.example", "Sam", "Rivera", "biz-northwind")
TRAVEL_FUND = fund("fund-travel", "Travel")
LINK_MC = LinkCard("csmrpd_mc", "mastercard", "8811", nickname="Link MC", is_default=True)
JORDAN = LinkUser("lnkusr_jordan", "jordan@northwind.example", "Jordan Alvarez", cards=(LINK_MC,))
CHECKOUT = "https://breville.example/checkout"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"look_every": 0.01}


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


def _card_input(
    *,
    number: str = "4242 4242 4242 4242",
    cvc: str = "842",
    wallet_kind: str = "card",
    nickname: str = "Breville Visa",
) -> Json:
    return {
        "number": number,
        "cvc": cvc,
        "expiry_month": 8,
        "expiry_year": 2029,
        "cardholder_name": "Sam Rivera",
        "billing_postal_code": "94107",
        "billing_country": "US",
        "wallet_kind": wallet_kind,
        "nickname": nickname,
        "hint": "Use for kitchen appliances",
    }


def _propose_checkout(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    fake_cloud_computer: FakeCloudComputer,
    *,
    amount: str = "349.00",
    snapshot: str = "Order Total $349.00\n[7] Pay now",
    extra: Json | None = None,
) -> Json:
    fake_cloud_computer.page(CHECKOUT, title="Breville Checkout", snapshot=snapshot)
    fake_cloud_computer.showing(CHECKOUT, title="Breville Checkout", snapshot=snapshot)
    fake_openai.reply(ToolCall("OpenUrl", {"url": CHECKOUT}, call_id="call-0"))
    args: Json = {
        "item": "Breville Bambino Plus",
        "amount": amount,
        "currency": "USD",
        "merchant": "Breville",
        "merchant_url": "https://breville.example",
        "pay_button": 7,
        **(extra or {}),
    }
    fake_openai.reply(ToolCall("RequestCardPurchase", args, call_id="call-1"))
    fake_openai.reply("Prepared checkout approval.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Buy the Breville Bambino Plus")
    return card_of(events)


def test_ws_save_update_list_and_backup_payment_card(rpc: Rpc) -> None:
    saved = rpc.call("vault.save_payment_card", {"card": _card_input(wallet_kind="shop_pay")})
    assert saved["kind"] == "payment_card"
    summary = saved["payment_card"]
    assert summary["brand"] == "Visa"
    assert summary["last4"] == "4242"
    assert summary["wallet_kind"] == "shop_pay"
    assert summary["nickname"] == "Breville Visa"
    assert "number" not in summary and "cvc" not in summary

    listed = rpc.call("vault.list")["entries"]
    assert listed == [saved]

    edited = rpc.call(
        "vault.update_payment_card",
        {
            "id": saved["id"],
            "card": {
                "expiry_month": 10,
                "expiry_year": 2030,
                "cardholder_name": "Sam Rivera",
                "billing_postal_code": "10001",
                "billing_country": "US",
                "wallet_kind": "card",
                "nickname": "Updated Visa",
                "hint": "Appliances and gifts",
            },
        },
    )
    assert edited["payment_card"]["last4"] == "4242"
    assert edited["payment_card"]["expiry_month"] == 10
    assert edited["payment_card"]["wallet_kind"] == "card"
    assert edited["payment_card"]["nickname"] == "Updated Visa"

    with pytest.raises(RpcError) as bad_luhn:
        rpc.call(
            "vault.save_payment_card",
            {"card": _card_input(number="4242 4242 4242 4243")},
        )
    assert bad_luhn.value.code == RpcErrorCode.INVALID_PARAMS

    exported = rpc.call("vault.export_backup", {"passphrase": "cedar-harbor-lantern-88"})
    assert exported["entry_count"] == 1

    deduped = rpc.call(
        "vault.import_backup",
        {"bundle": exported["bundle"], "passphrase": "cedar-harbor-lantern-88"},
    )
    assert deduped == {"imported": 0, "skipped": 1}

    rpc.call("vault.delete", {"id": saved["id"]})
    restored = rpc.call(
        "vault.import_backup",
        {"bundle": exported["bundle"], "passphrase": "cedar-harbor-lantern-88"},
    )
    assert restored == {"imported": 1, "skipped": 0}


def _setup_multi_wallet_card(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_ramp: FakeRamp,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
) -> tuple[Json, str]:
    switch_finance(ramp=True, link=True)
    name_cloud_computer()
    connect_ramp(rpc, browser, fake_ramp, SAM)
    fake_ramp.agent_card_funds(TRAVEL_FUND)
    fake_link.add_user(JORDAN)
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    browser.get("/oauth/callback", params=fake_link.returned(url, JORDAN))
    vault_card = rpc.call(
        "vault.save_payment_card",
        {
            "card": _card_input(
                number="4242424242424242", wallet_kind="shop_pay", nickname="My Shop"
            )
        },
    )
    card = _propose_checkout(
        fake_openai,
        rpc,
        fake_cloud_computer,
        extra={
            "ship_to": "Sam Rivera, 742 Market St",
            "return_policy": "30-day returns",
            "promo_note": "ESPRESSO10",
            "savings_display": "Saved $35.00",
            "gift_note": "Gift receipt",
            "buy_then_ceiling": "Buy under $400",
        },
    )
    return card, f"vault:{vault_card['id']}"


def test_ws_multi_wallet_options_and_select_wallet(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_ramp: FakeRamp,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    card, shop_wallet_id = _setup_multi_wallet_card(
        fake_openai, rpc, browser, fake_ramp, fake_link, fake_cloud_computer
    )
    purchase = card["body"]["purchase"]
    assert purchase["provider"] == "ramp"
    assert [opt["provider"] for opt in purchase["wallet_options"]] == [
        "ramp",
        "link",
        "shop_pay",
    ]
    switched = rpc.call(
        "approval.select_wallet",
        {"approval_id": card["id"], "wallet_id": shop_wallet_id, "expected_revision": 1},
    )["card"]
    assert switched["content_revision"] == 2
    assert switched["state_revision"] > card["state_revision"]
    assert switched["body"]["purchase"]["provider"] == "shop_pay"
    assert switched["body"]["purchase"]["app"] == "Shop Pay"
    assert switched["body"]["purchase"]["ship_to"] == "Sam Rivera, 742 Market St"
    assert [opt["selected"] for opt in switched["body"]["purchase"]["wallet_options"]] == [
        False,
        False,
        True,
    ]
    updates = [
        event["payload"]["card"]
        for event in rpc.received()
        if event["type"] == "approval.update" and event["payload"]["card"]["id"] == card["id"]
    ]
    assert updates
    assert updates[-1]["content_revision"] == 2

    with pytest.raises(RpcError):
        rpc.call(
            "approval.select_wallet",
            {"approval_id": card["id"], "wallet_id": "ramp:fund-travel", "expected_revision": 1},
        )
    with pytest.raises(RpcError):
        rpc.call(
            "approval.select_wallet",
            {"approval_id": card["id"], "wallet_id": "vault:missing", "expected_revision": 2},
        )


def test_ws_select_wallet_rebinds_passkey_to_new_revision_and_pays(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_ramp: FakeRamp,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    card, shop_wallet_id = _setup_multi_wallet_card(
        fake_openai, rpc, browser, fake_ramp, fake_link, fake_cloud_computer
    )
    pk = FakePasskey("device-switch-test")
    rpc.call(
        "passkey.register",
        {"device_id": pk.device_id, "public_key": pk.public_key, "algorithm": pk.algorithm},
    )
    stale_begun = rpc.call(
        "passkey.begin",
        {"approval_id": card["id"], "expected_revision": 1, "device_id": pk.device_id},
    )
    rpc.call(
        "approval.select_wallet",
        {"approval_id": card["id"], "wallet_id": shop_wallet_id, "expected_revision": 1},
    )
    with pytest.raises(RpcError):
        rpc.call(
            "approval.decide",
            {
                "approval_id": card["id"],
                "decision": "approve",
                "expected_revision": 2,
                "passkey": {
                    "challenge_id": stale_begun["challenge_id"],
                    "signature": pk.sign(stale_begun["challenge"]),
                },
            },
        )
    fake_cloud_computer.checkout = CheckoutResult(
        "confirmed",
        "Purchased at Breville",
        page=Page(CHECKOUT, "Order Confirmed", "Order BRV-4021 total $349.00"),
    )
    fresh_begun = rpc.call(
        "passkey.begin",
        {"approval_id": card["id"], "expected_revision": 2, "device_id": pk.device_id},
    )
    rpc.call(
        "approval.decide",
        {
            "approval_id": card["id"],
            "decision": "approve",
            "expected_revision": 2,
            "passkey": {
                "challenge_id": fresh_begun["challenge_id"],
                "signature": pk.sign(fresh_begun["challenge"]),
            },
        },
    )
    updates = updates_until_settled(rpc)
    assert updates[-1]["status"] == "sent"
    assert updates[-1]["body"]["purchase"]["receipt"]["paid_with"] == "Shop Pay ·· 4242"
    fill = next(r.body for r in fake_cloud_computer.requests if r.path == "/browser/fill-and-pay")
    assert fill["card"]["number"] == "4242424242424242"


def test_ws_expired_checkout_and_live_price_drift_blocked(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_ramp: FakeRamp,
    fake_cloud_computer: FakeCloudComputer,
    clock: MovableClock,
) -> None:
    switch_finance(ramp=True, link=False)
    name_cloud_computer()
    connect_ramp(rpc, browser, fake_ramp, SAM)
    fake_ramp.agent_card_funds(TRAVEL_FUND)
    vault_card = rpc.call("vault.save_payment_card", {"card": _card_input()})

    expired_card = _propose_checkout(
        fake_openai,
        rpc,
        fake_cloud_computer,
        extra={"pay_with": "Breville Visa"},
    )
    clock.now += timedelta(hours=24)
    with pytest.raises(RpcError) as refused:
        decide(rpc, expired_card, "approve")
    assert refused.value.code == RpcErrorCode.INVALID_PARAMS
    assert "24 hours" in refused.value.message
    with pytest.raises(RpcError):
        rpc.call(
            "approval.select_wallet",
            {
                "approval_id": expired_card["id"],
                "wallet_id": f"vault:{vault_card['id']}",
                "expected_revision": 1,
            },
        )
    dismissed = decide(rpc, expired_card, "dismiss")
    assert dismissed["status"] == "dismissed"

    drift_card = _propose_checkout(
        fake_openai,
        rpc,
        fake_cloud_computer,
        extra={"pay_with": "Breville Visa"},
    )
    fake_cloud_computer.showing(
        CHECKOUT, title="Breville Checkout", snapshot="Order Total $399.00\n[7] Pay now"
    )
    decide(rpc, drift_card, "approve")
    updates = updates_until_settled(rpc)
    assert updates[-1]["status"] == "failed"
    assert "$349.00" in updates[-1]["lifecycle"]["problem"]
    assert "$399.00" in updates[-1]["lifecycle"]["problem"]
    assert not [r for r in fake_cloud_computer.requests if r.path == "/browser/fill-and-pay"]


def test_ws_switching_from_link_to_vault_cancels_link_spend_request(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_link: FakeLink,
    fake_cloud_computer: FakeCloudComputer,
) -> None:
    switch_finance(ramp=False, link=True)
    name_cloud_computer()
    fake_link.add_user(JORDAN)
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    browser.get("/oauth/callback", params=fake_link.returned(url, JORDAN))
    vault_card = rpc.call("vault.save_payment_card", {"card": _card_input()})

    card = _propose_checkout(fake_openai, rpc, fake_cloud_computer, extra={"pay_with": "8811"})
    assert card["body"]["purchase"]["provider"] == "link"
    req_id = fake_link.only_spend_request().id

    switched = rpc.call(
        "approval.select_wallet",
        {
            "approval_id": card["id"],
            "wallet_id": f"vault:{vault_card['id']}",
            "expected_revision": 1,
        },
    )["card"]
    assert switched["body"]["purchase"]["provider"] == "vault_card"
    assert fake_link.spend_requests[req_id].status == "canceled"
