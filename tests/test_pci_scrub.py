"""Tests for Unicode-obfuscation-resistant PCI and secret scrubbing across Atlas surfaces."""

from __future__ import annotations

import base64
import sqlite3
from contextlib import closing

import pytest
from pydantic import SecretStr

from atlas.forgotten_topics import topic_of
from atlas.memory import credentials
from atlas.pci_scrub import find_pci, holds_pci, scrub_pci
from atlas.store import references, rolodex_forgotten, vault
from atlas.store.db import connect
from atlas.store.references import NewReference
from atlas.text_security import redact
from atlas.vault_entries import PaymentCardDetails

_VAULT_KEY = base64.urlsafe_b64encode(bytes(range(32))).decode()


def _db() -> sqlite3.Connection:
    return connect()


def test_detects_and_scrubs_plain_and_unicode_obfuscated_cards() -> None:
    plain = "Charge Visa 4111-1111-1111-1111 exp 09/28 CVV 842 please."
    assert holds_pci(plain)
    scrubbed = scrub_pci(plain)
    assert "4111" not in scrubbed
    assert "09/28" not in scrubbed
    assert "842" not in scrubbed
    assert "[REDACTED]" in scrubbed

    obfuscated = (
        "Card 4111\u200b-\u200d1111\u00ad-1111\ufeff-1111, "
        "e\u200bxp 12/2029, C\u200bV\u200cV: 9\u200b01"
    )
    matches = find_pci(obfuscated)
    assert any(m.kind == "card" and m.obfuscated for m in matches)
    assert any(m.kind == "cvv" for m in matches)
    assert any(m.kind == "expiry" for m in matches)
    cleaned = scrub_pci(obfuscated)
    assert "4111" not in cleaned
    assert "1111" not in cleaned
    assert "9\u200b01" not in cleaned
    assert "12/2029" not in cleaned


def test_detects_fullwidth_and_math_bold_card_digits() -> None:
    fullwidth = (
        "My card is \uff14\uff11\uff11\uff11 \uff11\uff11\uff11\uff11 "
        "\uff11\uff11\uff11\uff11 \uff11\uff11\uff11\uff11"
    )
    assert holds_pci(fullwidth)
    cleaned = scrub_pci(fullwidth)
    assert "\uff14" not in cleaned
    assert "[REDACTED]" in cleaned


def test_avoids_false_positives_on_non_pci_numbers() -> None:
    benign = (
        "Call +1 (415) 555-0199, order #4111111111111112, timestamp 1734420000000, "
        "or ticket PROJ-1234567890123456."
    )
    assert not holds_pci(benign)
    assert scrub_pci(benign) == benign


def test_memory_credentials_and_text_security_block_obfuscated_pci_and_keys() -> None:
    obfuscated_card = "Backup card 5500\u200b-0000\u200b-0000\u200b-0004"
    assert credentials.holds_a_credential(obfuscated_card)
    assert "5500" not in credentials.masked(obfuscated_card)
    assert "5500" not in redact(obfuscated_card)

    obfuscated_key = "Use key sk\u200b_live_1234567890abcdef1234"
    assert credentials.holds_a_credential(obfuscated_key)
    assert "1234567890abcdef" not in credentials.masked(obfuscated_key)
    assert "1234567890abcdef" not in redact(obfuscated_key)


def test_forget_queue_and_references_never_store_raw_pci() -> None:
    db = _db()
    try:
        topic = topic_of("Backup Visa 4111\u200b-1111-1111-1111 CVV 731")
        marker = rolodex_forgotten.keep_marker(db, [topic], now=1000.0)
        assert all("4111" not in t and "731" not in t for t in marker.topics)

        ref = references.add_reference(
            db,
            NewReference(
                kind="text",
                title="Billing note",
                content="Use 4111\u200b-1111-1111-1111 exp 08/29 cvv 555",
                note="Card 4111-1111-1111-1111",
            ),
            now=1000.0,
        )
        assert ref.content is not None and "4111" not in ref.content and "555" not in ref.content
        assert "4111" not in ref.note
    finally:
        db.close()


def test_vault_saved_details_handles_payment_cards_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ATLAS_VAULT_KEY", _VAULT_KEY)
    with closing(_db()) as db:
        vault.save_payment_card(
            db,
            PaymentCardDetails(
                cardholder_name="Alex Rivera",
                number=SecretStr("4111-1111-1111-1111"),
                expiry_month=9,
                expiry_year=2028,
                cvc=SecretStr("842"),
            ),
            now=1000.0,
        )
        details = vault.saved_details(db)
        assert details is not None
        assert any("4111" in d for d in details)
