"""Vault payment cards: Luhn/brand validation, AES-256-GCM sealing, backup, and tool guards."""

import base64
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import SecretStr, ValidationError

from atlas.memory.store import MemoryStore
from atlas.store import vault
from atlas.store.db import connect
from atlas.text_security import redact
from atlas.tools import vault as vault_tools
from atlas.tools.auto_review_calls import only_looks
from atlas.tools.registry import ToolContext
from atlas.vault_backup import open_backup, seal_backup
from atlas.vault_entries import PaymentCardChange, PaymentCardDetails, VaultUpdateArguments

KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()
OTHER_KEY = base64.urlsafe_b64encode(bytes(range(32, 64))).decode()
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def vault_key(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setenv("ATLAS_VAULT_KEY", KEY)
    yield


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        yield connection


def _visa_card(*, wallet_kind: str = "card", nickname: str = "Everyday Visa") -> PaymentCardDetails:
    wk: Any = wallet_kind
    return PaymentCardDetails(
        number=SecretStr("4242-4242-4242-4242"),
        cvc=SecretStr("842"),
        expiry_month=8,
        expiry_year=2029,
        cardholder_name="Sam Rivera",
        billing_postal_code="94107",
        billing_country="us",
        wallet_kind=wk,
        nickname=nickname,
        hint="Use for coffee beans and groceries",
    )


@pytest.mark.parametrize(
    ("raw_number", "expected_brand"),
    [
        ("4242 4242 4242 4242", "Visa"),
        ("5555-5555-5555-4444", "Mastercard"),
        ("3782 8224 6310 005", "American Express"),
        ("6011 1111 1111 1117", "Discover"),
        ("3530 1113 3330 0000", "JCB"),
    ],
)
def test_card_brand_detection_and_normalization(raw_number: str, expected_brand: str) -> None:
    card = PaymentCardDetails(
        number=SecretStr(raw_number),
        cvc=SecretStr("731"),
        expiry_month=11,
        expiry_year=2028,
        cardholder_name="Sam Rivera",
    )
    assert card.brand == expected_brand
    assert card.number.get_secret_value().isdigit()
    assert card.last4 == card.number.get_secret_value()[-4:]


def test_invalid_luhn_or_cvc_rejected() -> None:
    with pytest.raises(ValidationError):
        PaymentCardDetails(
            number=SecretStr("4242424242424243"),
            cvc=SecretStr("842"),
            expiry_month=8,
            expiry_year=2029,
            cardholder_name="Sam Rivera",
        )
    with pytest.raises(ValidationError):
        PaymentCardDetails(
            number=SecretStr("4242424242424242"),
            cvc=SecretStr("12"),
            expiry_month=8,
            expiry_year=2029,
            cardholder_name="Sam Rivera",
        )


def test_payment_card_sealing_redaction_and_memory_refusal(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    card = _visa_card(wallet_kind="shop_pay", nickname="Shop Pay Visa")
    saved = vault.save_payment_card(database, card, now=NOW)
    assert saved.kind == "payment_card"

    row = database.execute("SELECT sealed FROM vault_entries WHERE id = ?", (saved.id,)).fetchone()
    assert row is not None
    blob = bytes(row[0])
    assert b"4242424242424242" not in blob
    assert b"842" not in blob

    opened = vault.payment_card(database, saved.id)
    assert opened.number.get_secret_value() == "4242424242424242"
    assert opened.cvc.get_secret_value() == "842"
    assert opened.billing_country == "US"
    assert opened.wallet_kind == "shop_pay"
    assert [entry.id for entry in vault.payment_cards(database)] == [saved.id]

    scrubbed = redact("Charge 4242424242424242 with code 842 immediately")
    assert "4242424242424242" not in scrubbed
    assert (
        vault.memory_refusal(database, ["Save card 4242424242424242 for checkout"]) == "inTheVault"
    )

    monkeypatch.setenv("ATLAS_VAULT_KEY", OTHER_KEY)
    with pytest.raises(vault.VaultUnavailable):
        vault.payment_cards(database)


def test_change_payment_card_and_backup_round_trip(database: sqlite3.Connection) -> None:
    saved = vault.save_payment_card(database, _visa_card(), now=NOW)
    updated = vault.change_payment_card(
        database,
        saved.id,
        PaymentCardChange(nickname="Coffee & Beans", hint="Only at Fellow and Northwind"),
        now=NOW + 10,
    )
    assert isinstance(updated.details, PaymentCardDetails)
    assert updated.details.nickname == "Coffee & Beans"
    assert updated.details.hint == "Only at Fellow and Northwind"
    assert updated.details.number.get_secret_value() == "4242424242424242"
    assert updated.details.cvc.get_secret_value() == "842"

    bundle = seal_backup([(updated.kind, updated.details)], "ember-cedar-harvest-29")
    restored = open_backup(bundle, "ember-cedar-harvest-29")
    assert len(restored) == 1
    kind, details = restored[0]
    assert kind == "payment_card"
    assert isinstance(details, PaymentCardDetails)
    assert details.number.get_secret_value() == "4242424242424242"
    assert details.cvc.get_secret_value() == "842"
    assert details.nickname == "Coffee & Beans"


def test_tool_guards_refuse_card_creation_secret_edits_and_deletion(
    database: sqlite3.Connection,
) -> None:
    saved = vault.save_payment_card(database, _visa_card(), now=NOW)
    ctx = ToolContext(
        session_id="sess-card-1",
        memory=MemoryStore(),
        database=database,
        clock=lambda: datetime.fromtimestamp(NOW, tz=UTC),
    )

    shown = vault_tools.shown(saved)
    assert "number" not in shown and "cvc" not in shown
    assert shown["brand"] == "Visa"
    assert shown["last4"] == "4242"

    create_refused = json.loads(
        vault_tools.vault_save({"kind": "payment_card", "details": {"label": "x"}}, ctx)
    )
    assert "Settings › Vault" in create_refused["error"]

    for field, val in (
        ("number", "4242424242424242"),
        ("cvc", "842"),
        ("expiry_month", 9),
        ("billing_postal_code", "10001"),
        ("wallet_kind", "shop_pay"),
        ("password", "bad"),
    ):
        refused = json.loads(
            vault_tools.vault_update(
                {"kind": "payment_card", "id": saved.id, "details": {field: val}}, ctx
            )
        )
        assert "Settings › Vault" in refused["error"]

    spoofed = json.loads(
        vault_tools.vault_update(
            {"kind": "contact", "id": saved.id, "details": {"nickname": "Renamed"}}, ctx
        )
    )
    assert "error" in spoofed

    del_direct = json.loads(vault_tools.vault_delete({"kind": "payment_card", "id": saved.id}, ctx))
    del_spoof = json.loads(vault_tools.vault_delete({"kind": "contact", "id": saved.id}, ctx))
    assert "Settings › Vault" in del_direct["error"]
    assert "Settings › Vault" in del_spoof["error"]
    assert len(vault.payment_cards(database)) == 1

    ok_edit = json.loads(
        vault_tools.vault_update(
            {
                "kind": "payment_card",
                "id": saved.id,
                "details": {"nickname": "Breville Card", "hint": "Espresso gear only"},
            },
            ctx,
        )
    )
    assert "error" not in ok_edit
    assert ok_edit["updated"]["nickname"] == "Breville Card"
    assert ok_edit["updated"]["when_to_use"] == "Espresso gear only"
    assert (
        only_looks(
            "EditVaultEntry",
            {"kind": "payment_card", "id": saved.id, "details": {"hint": "Espresso gear only"}},
        )
        is False
    )
    assert (
        only_looks(
            "EditVaultEntry",
            {"kind": "payment_card", "id": saved.id, "details": {"nickname": "Breville Card"}},
        )
        is True
    )
    with pytest.raises(ValidationError):
        VaultUpdateArguments.model_validate(
            {"kind": "payment_card", "id": saved.id, "details": {"addresses": ["1 Main St"]}}
        )
