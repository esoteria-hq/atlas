"""Post-charge total check against the confirmation page after a confirmed checkout."""

import sqlite3
from typing import Any

import pytest

from atlas.approvals.checkouts import (
    _settled,  # pyright: ignore[reportPrivateUsage] - tests settled outcome assembly directly
)
from atlas.approvals.purchase_totals import (
    charged_total,
)
from atlas.integrations import money
from atlas.integrations.cloud_computer_checkout import CheckoutResult
from atlas.integrations.cloud_computer_types import Page
from atlas.store.approvals import Card

type Json = dict[str, Any]


def _card(amount_minor: int = 39900, currency: str = "USD") -> Card:
    payload: Json = {
        "provider": "link",
        "merchant": "SaaStr",
        "merchant_url": "https://saastr.example",
        "item": "SaaStr Annual ticket",
        "amount": money.money(amount_minor, currency),
        "card": {"id": "csmrpd_visa", "brand": "Visa", "last4": "4242"},
        "line_items": [],
    }
    return Card(
        id="card-1",
        session_id="session-1",
        tool_call_id="call-1",
        connection_id=None,
        account="maya@acme.com",
        kind="finance.buy",
        payload=payload,
        proposed_payload=None,
        summary="Buy ticket",
        status="sending",
        problem=None,
        result_id=None,
        result_link=None,
        outcome=None,
        created_at=1_700_000_000.0,
        decided_at=None,
    )


def _confirmed(snapshot: str, *, title: str = "Order confirmed") -> CheckoutResult:
    return CheckoutResult(
        "confirmed",
        "Paid with the card ending 1984: the site confirmed the order.",
        page=Page("https://saastr.example/orders/123", title, snapshot),
    )


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        ("Subtotal: $350.00\nTax: $49.00\nGrand total: $399.00", money.money(39900, "USD")),
        ("Order total $399.00", money.money(39900, "USD")),
        ("Amount charged: $399.00", money.money(39900, "USD")),
        ("Amount paid: $399.00", money.money(39900, "USD")),
        ("Total charged: $399.00", money.money(39900, "USD")),
        ("Total paid: $399.00", money.money(39900, "USD")),
        ("Total: $399.00", money.money(39900, "USD")),
        ("Subtotal: $300.00\nTotal\n$399.00", money.money(39900, "USD")),
        ("Order total: ¥5,000", money.money(5000, "JPY")),
        ("Amount charged: 12.500 KWD", money.money(12500, "KWD")),
        ("Total (CAD): $412.50", money.money(41250, "CAD")),
        ("Order total: €399.00", money.money(39900, "EUR")),
        ("Amount paid: GBP 1,296.00", money.money(129600, "GBP")),
    ],
)
def test_charged_total_parses_labeled_totals_with_currency_minor_units(
    snapshot: str, expected: Json
) -> None:
    assert charged_total(snapshot, default_currency="USD") == expected


@pytest.mark.parametrize(
    "snapshot",
    [
        "Subtotal: $350.00\nShipping: $10.00",
        "Sub-total: $350.00",
        "Total: 3 items",
        "Total: $100.00 - $200.00",
        "Total: $12.34.56",
        "Total: $100.00\nTotal: $200.00",
        "Thanks for your order!",
    ],
)
def test_charged_total_ignores_subtotals_and_ambiguous_or_unparseable_pages(snapshot: str) -> None:
    assert charged_total(snapshot, default_currency="USD") is None


def test_matching_confirmation_total_keeps_said_byte_identical(
    migrated_database: sqlite3.Connection,
) -> None:
    card = _card(39900, "USD")
    paid = _settled(
        card,
        migrated_database,
        _confirmed("Subtotal: $350.00\nGrand total: $399.00"),
        last4="1984",
        valid_until="",
    )

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert paid.outcome["said"] == (
        "Paid $399.00 at SaaStr with Link's one-time card ending 1984: "
        "Paid with the card ending 1984: the site confirmed the order."
    )
    assert "total_mismatch" not in paid.outcome
    assert "charged_amount" not in paid.outcome


def test_subtotal_only_page_keeps_said_byte_identical(
    migrated_database: sqlite3.Connection,
) -> None:
    card = _card(39900, "USD")
    paid = _settled(
        card,
        migrated_database,
        _confirmed("Order confirmed!\nSubtotal: $420.00"),
        last4="1984",
        valid_until="",
    )

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert paid.outcome["said"] == (
        "Paid $399.00 at SaaStr with Link's one-time card ending 1984: "
        "Paid with the card ending 1984: the site confirmed the order."
    )
    assert "total_mismatch" not in paid.outcome
    assert "charged_amount" not in paid.outcome


def test_higher_charged_total_records_mismatch_and_explains_difference(
    migrated_database: sqlite3.Connection,
) -> None:
    card = _card(39900, "USD")
    paid = _settled(
        card,
        migrated_database,
        _confirmed("Subtotal: $399.00\nTax: $29.99\nGrand total: $428.99"),
        last4="1984",
        valid_until="",
    )

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert paid.outcome["total_mismatch"] is True
    assert paid.outcome["charged_amount"] == money.money(42899, "USD")
    said = str(paid.outcome["said"])
    assert "$428.99" in said
    assert "$399.00" in said
    assert "$29.99 more" in said
    assert "refund" in said and "cancel" in said and "dispute" in said


def test_lower_charged_total_records_mismatch_and_explains_difference(
    migrated_database: sqlite3.Connection,
) -> None:
    card = _card(39900, "USD")
    paid = _settled(
        card,
        migrated_database,
        _confirmed("Promo applied\nAmount charged: $350.00"),
        last4="1984",
        valid_until="",
    )

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert paid.outcome["total_mismatch"] is True
    assert paid.outcome["charged_amount"] == money.money(35000, "USD")
    said = str(paid.outcome["said"])
    assert "$350.00" in said
    assert "$399.00" in said
    assert "$49.00 less" in said
    assert "refund" in said and "cancel" in said and "dispute" in said


def test_currency_mismatch_records_mismatch_and_names_both_currencies(
    migrated_database: sqlite3.Connection,
) -> None:
    card = _card(39900, "USD")
    paid = _settled(
        card,
        migrated_database,
        _confirmed("Order total: €399.00"),
        last4="1984",
        valid_until="",
    )

    assert paid.status == "sent"
    assert paid.outcome is not None
    assert paid.outcome["total_mismatch"] is True
    assert paid.outcome["charged_amount"] == money.money(39900, "EUR")
    said = str(paid.outcome["said"])
    assert "€399.00" in said and "EUR" in said
    assert "$399.00" in said and "USD" in said
    assert "refund" in said and "cancel" in said and "dispute" in said
