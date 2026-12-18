"""Unit tests for multi-currency formatting, spend/portfolio builders, and env-gated adapters."""

from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from atlas.integrations import finance_summary as fs


def test_format_minor_handles_two_decimal_zero_decimal_three_decimal_and_negatives() -> None:
    assert fs.format_minor(0, "USD") == "$0.00"
    assert fs.format_minor(125_050, "USD") == "$1,250.50"
    assert fs.format_minor(-999, "USD") == "-$9.99"
    assert fs.format_minor(45_000, "EUR") == "€450.00"
    assert fs.format_minor(12_345, "GBP") == "£123.45"
    assert fs.format_minor(15_800, "JPY") == "¥15,800"
    assert fs.format_minor(-500, "JPY") == "-¥500"
    assert fs.format_minor(25_000, "KRW") == "₩25,000"
    assert fs.format_minor(12_500, "CAD") == "125.00 CAD"
    assert fs.format_minor(12_500, "AUD") == "125.00 AUD"
    assert fs.format_minor(12_500, "CHF") == "125.00 CHF"
    assert fs.format_minor(1_234, "KWD") == "1.234 KWD"
    # Large integer minor units stay exact with zero floating-point drift.
    assert fs.format_minor(10**16 + 7, "USD") == "$100,000,000,000,000.07"


def test_major_to_minor_uses_exact_decimal_arithmetic() -> None:
    assert fs.major_to_minor("19.99", "USD") == 1999
    assert fs.major_to_minor(0.1 + 0.2, "USD") == 30
    assert fs.major_to_minor("1500", "JPY") == 1500
    assert fs.major_to_minor("1.234", "KWD") == 1234


def test_build_spend_card_aggregates_sorts_colors_and_caps_default_filters_at_five() -> None:
    transactions = [
        fs.SpendTransaction("AWS", "Cloud & Infra", 420_000, "USD", "2026-12-10", "Mercury"),
        fs.SpendTransaction("GCP", "Cloud & Infra", 80_000, "USD", "2026-12-11", "Brex"),
        fs.SpendTransaction("Delta Air", "Travel", 310_000, "USD", "2026-12-12", "Ramp"),
        fs.SpendTransaction("Figma", "Software & SaaS", 180_000, "USD", "2026-12-13", "Brex"),
        fs.SpendTransaction("Sweetgreen", "Meals", 95_000, "USD", "2026-12-14", "Ramp"),
        fs.SpendTransaction("WeWork", "Office", 70_000, "USD", "2026-12-09", "Mercury"),
        fs.SpendTransaction("FedEx", "Shipping", 45_000, "USD", "2026-12-08", "Brex"),
        fs.SpendTransaction("Uber", "Transit", 25_000, "USD", "2026-12-07", "Plaid"),
        fs.SpendTransaction("Refund", "Travel", -10_000, "USD", "2026-12-14", "Ramp"),
    ]

    card = fs.build_spend_card(
        transactions,
        options=fs.SpendCardOptions(
            title="Monthly Spending Breakdown",
            period="Last 30 days",
            currency="USD",
        ),
    )

    assert card.kind == "finance_spend"
    assert card.total_minor == 1_225_000
    assert [c.name for c in card.categories] == [
        "Cloud & Infra",
        "Travel",
        "Software & SaaS",
        "Meals",
        "Office",
        "Shipping",
        "Transit",
    ]
    assert card.categories[0].amount_minor == 500_000
    assert card.categories[0].transaction_count == 2
    assert [c.color_index for c in card.categories] == [0, 1, 2, 3, 4, 5, 6]
    assert len(card.default_selected_categories) == 5
    assert card.default_selected_categories == [c.id for c in card.categories[:5]]
    assert card.sources == ["Mercury", "Brex", "Ramp", "Plaid"]
    assert all(tx.amount_minor > 0 for tx in card.transactions)


def test_build_spend_card_respects_explicit_selected_categories_capped_at_five() -> None:
    transactions = [
        fs.SpendTransaction(
            f"M{i}", f"Cat {i}", (10 - i) * 1000, "USD", f"2026-12-0{i + 1}", "Brex"
        )
        for i in range(7)
    ]

    card = fs.build_spend_card(
        transactions,
        options=fs.SpendCardOptions(
            selected_categories=("Cat 6", "Cat 4", "Cat 2", "Cat 0", "Cat 5", "Cat 3"),
        ),
    )

    assert len(card.default_selected_categories) == 5
    assert card.default_selected_categories == ["cat-6", "cat-4", "cat-2", "cat-0", "cat-5"]


def test_build_portfolio_card_sorts_holdings_computes_clean_allocations_and_change_label() -> None:
    positions = [
        fs.PortfolioPosition("Bitcoin", "Coinbase", 250_000, "USD", "crypto", "BTC", 8.0),
        fs.PortfolioPosition("Operating Checking", "Mercury", 500_000, "USD", "cash", None, 0.0),
        fs.PortfolioPosition("VOO · S&P 500 ETF", "Alpaca", 250_000, "USD", "etf", "VOO", 4.0),
    ]

    card = fs.build_portfolio_card(
        positions,
        options=fs.PortfolioCardOptions(title="Portfolio Snapshot", as_of="As of 2026-12-16"),
    )

    assert card.kind == "portfolio"
    assert card.total_minor == 1_000_000
    assert [h.name for h in card.holdings] == [
        "Operating Checking",
        "Bitcoin",
        "VOO · S&P 500 ETF",
    ]
    assert [h.allocation_pct for h in card.holdings] == [50.0, 25.0, 25.0]
    assert round(sum(h.allocation_pct for h in card.holdings), 2) == 100.0
    assert card.change_label == "+3.0%"
    assert card.sources == ["Mercury", "Coinbase", "Alpaca"]


def test_build_portfolio_card_three_equal_holdings_sum_to_100() -> None:
    positions = [
        fs.PortfolioPosition("Alpha", "Alpaca", 10_000, "USD", "equity", "ALP"),
        fs.PortfolioPosition("Beta", "Alpaca", 10_000, "USD", "equity", "BET"),
        fs.PortfolioPosition("Gamma", "Alpaca", 10_000, "USD", "equity", "GAM"),
    ]

    card = fs.build_portfolio_card(positions)

    assert card.total_minor == 30_000
    assert round(sum(h.allocation_pct for h in card.holdings), 2) == 100.0
    assert all(0.0 <= h.allocation_pct <= 100.0 for h in card.holdings)


def test_provider_status_reflects_env_vars(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "PLAID_ACCESS_TOKEN",
        "PLAID_CLIENT_ID",
        "PLAID_SECRET",
        "COINBASE_API_KEY",
        "ALPACA_API_KEY",
        "ALPACA_API_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)

    empty = fs.provider_status()
    assert not empty.plaid_configured
    assert not empty.coinbase_configured
    assert not empty.alpaca_configured

    monkeypatch.setenv("PLAID_ACCESS_TOKEN", "access-sandbox-1")
    monkeypatch.setenv("PLAID_CLIENT_ID", "client-1")
    monkeypatch.setenv("PLAID_SECRET", "secret-1")
    monkeypatch.setenv("COINBASE_API_KEY", "cb-key-1")
    monkeypatch.setenv("ALPACA_API_KEY", "alpaca-key-1")
    monkeypatch.setenv("ALPACA_API_SECRET", "alpaca-secret-1")

    ready = fs.provider_status()
    assert ready.plaid_configured
    assert ready.coinbase_configured
    assert ready.alpaca_configured


def test_plaid_transactions_adapter_parses_and_redacts_secrets_on_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PLAID_ACCESS_TOKEN", "plaid-super-secret-token")
    monkeypatch.setenv("PLAID_CLIENT_ID", "plaid-client-id")
    monkeypatch.setenv("PLAID_SECRET", "plaid-secret-value")
    monkeypatch.setenv("PLAID_ENV", "sandbox")

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode())
        assert body["access_token"] == "plaid-super-secret-token"
        if request.url.path == "/transactions/get":
            return httpx.Response(
                200,
                json={
                    "accounts": [{"account_id": "acc-1", "name": "Sapphire Reserve"}],
                    "transactions": [
                        {
                            "merchant_name": "Blue Bottle Coffee",
                            "amount": 12.50,
                            "iso_currency_code": "USD",
                            "date": "2026-12-14",
                            "account_id": "acc-1",
                            "personal_finance_category": {"primary": "FOOD_AND_DRINK"},
                        },
                        {
                            "name": "Direct Deposit",
                            "amount": -5000.00,
                            "iso_currency_code": "USD",
                            "date": "2026-12-13",
                            "account_id": "acc-1",
                        },
                    ],
                },
            )
        return httpx.Response(401, json={"error_message": "bad token"})

    fs.set_transport(httpx.MockTransport(handler))
    try:
        txs = asyncio.run(fs.fetch_plaid_transactions("2026-11-16", "2026-12-16"))
    finally:
        fs.set_transport(None)

    assert len(txs) == 1
    assert txs[0].merchant == "Blue Bottle Coffee"
    assert txs[0].amount_minor == 1250
    assert txs[0].category == "Food & Drink"
    assert txs[0].account == "Sapphire Reserve"
    assert txs[0].source == "Plaid"

    fs.set_transport(httpx.MockTransport(lambda _req: httpx.Response(401, text="invalid secret")))
    try:
        with pytest.raises(fs.FinanceProviderError) as exc_info:
            asyncio.run(fs.fetch_plaid_transactions("2026-11-16", "2026-12-16"))
    finally:
        fs.set_transport(None)

    err_text = str(exc_info.value)
    assert "plaid-super-secret-token" not in err_text
    assert "plaid-secret-value" not in err_text
    assert "401" in err_text


def test_coinbase_and_alpaca_adapters_parse_holdings(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("COINBASE_API_KEY", "cb-secret-key")
    monkeypatch.setenv("ALPACA_API_KEY", "alpaca-key")
    monkeypatch.setenv("ALPACA_API_SECRET", "alpaca-secret")

    def handler(request: httpx.Request) -> httpx.Response:
        if "coinbase.com" in str(request.url):
            assert request.headers["Authorization"] == "Bearer cb-secret-key"
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "BTC Wallet",
                            "currency": {"code": "BTC"},
                            "native_balance": {"amount": "4250.75", "currency": "USD"},
                        },
                        {
                            "name": "Zero Wallet",
                            "currency": {"code": "ETH"},
                            "native_balance": {"amount": "0.00", "currency": "USD"},
                        },
                    ]
                },
            )
        if request.url.path == "/v2/account":
            assert request.headers["APCA-API-KEY-ID"] == "alpaca-key"
            return httpx.Response(200, json={"cash": "1500.25", "currency": "USD"})
        if request.url.path == "/v2/positions":
            return httpx.Response(
                200,
                json=[
                    {
                        "symbol": "VOO",
                        "asset_class": "us_equity",
                        "market_value": "12000.50",
                        "unrealized_plpc": "0.064",
                    }
                ],
            )
        return httpx.Response(404)

    fs.set_transport(httpx.MockTransport(handler))
    try:
        cb = asyncio.run(fs.fetch_coinbase_holdings())
        alpaca = asyncio.run(fs.fetch_alpaca_holdings())
    finally:
        fs.set_transport(None)

    assert len(cb) == 1
    assert cb[0].symbol == "BTC"
    assert cb[0].value_minor == 425_075
    assert cb[0].asset_class == "crypto"

    assert len(alpaca) == 2
    by_name = {pos.name: pos for pos in alpaca}
    assert by_name["Alpaca Cash"].value_minor == 150_025
    assert by_name["Alpaca Cash"].asset_class == "cash"
    assert by_name["VOO"].value_minor == 1_200_050
    assert by_name["VOO"].change_pct == pytest.approx(6.4)
