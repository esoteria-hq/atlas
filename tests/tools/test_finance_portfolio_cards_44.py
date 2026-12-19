"""Tests for ReadFinance, ReadPortfolio, ShowInfoCards finance validation, Markdown fallback, and
subagent/toolset manifests."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.info_cards import FinanceSpendCard, InfoCardsShownPayload, PortfolioCard
from atlas.integrations import finance_summary as fs
from atlas.memory.store import MemoryStore
from atlas.store import sessions
from atlas.store.db import connect
from atlas.store.sessions import Message, ToolCall
from atlas.tools import finance_cards
from atlas.tools.finance import FINANCE_PRIVACY_NOTE
from atlas.tools.info_cards import cards_shown, show_info_cards
from atlas.tools.registry import JsonObject, ToolContext, registered_names, subagent_manifest
from atlas.tools.send_to_user import send_to_user
from atlas.tools.sent_message import fallback_line
from atlas.tools.subagent_types import unplaced
from atlas.tools.tool_context import CatalogContext, RunContext
from atlas.tools.toolsets import TOOLSETS
from tests.api.finance_chat import connect as connect_finance
from tests.api.finance_chat import connect_brex, run_tool
from tests.api.rpc import Rpc
from tests.fakes.fake_brex import BrexUser, FakeBrex
from tests.fakes.fake_finance_mcp import FinanceUser
from tests.fakes.fake_mercury import FakeMercury
from tests.fakes.fake_openai import FakeOpenAI

_PRIYA_BREX = BrexUser("bu-priya", "priya@acme.com", "Priya", "Rao")
_PRIYA_MERCURY = FinanceUser("mu-priya", "priya@acme.com", "Priya", "Rao", "org-acme", "Acme Corp")

_SPEND_CARD: JsonObject = {
    "kind": "finance_spend",
    "title": "Monthly Spending Breakdown",
    "period": "Last 30 days",
    "currency": "USD",
    "total_minor": 425_000,
    "sources": ["Mercury", "Brex"],
    "categories": [
        {
            "id": "saas",
            "name": "Software & SaaS",
            "amount_minor": 210_000,
            "transaction_count": 4,
            "color_index": 0,
        },
        {
            "id": "travel",
            "name": "Travel",
            "amount_minor": 145_000,
            "transaction_count": 2,
            "color_index": 1,
        },
        {
            "id": "meals",
            "name": "Meals",
            "amount_minor": 70_000,
            "transaction_count": 6,
            "color_index": 2,
        },
    ],
    "transactions": [
        {
            "merchant": "Figma",
            "category_id": "saas",
            "amount_minor": 120_000,
            "currency": "USD",
            "date": "2026-12-14",
            "account": "Acme Brex",
        }
    ],
    "default_selected_categories": ["saas", "travel", "meals"],
    "url": None,
}

_PORTFOLIO_CARD: JsonObject = {
    "kind": "portfolio",
    "title": "Portfolio Snapshot",
    "as_of": "As of 2026-12-16",
    "currency": "USD",
    "total_minor": 12_500_000,
    "change_label": "+4.8% 30d",
    "sources": ["Mercury", "Alpaca"],
    "holdings": [
        {
            "name": "Operating Checking",
            "symbol": None,
            "source": "Mercury",
            "asset_class": "cash",
            "value_minor": 7_500_000,
            "allocation_pct": 60.0,
            "change_pct": 0.0,
        },
        {
            "name": "VOO · S&P 500 ETF",
            "symbol": "VOO",
            "source": "Alpaca",
            "asset_class": "etf",
            "value_minor": 5_000_000,
            "allocation_pct": 40.0,
            "change_pct": 12.0,
        },
    ],
    "url": None,
}


@pytest.fixture
def chat_db() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as connection:
        sessions.create_session(connection, "s-fin", source="chat", model="m", now=1.0)
        sessions.add_message(connection, "s-fin", Message("user", "Show my spending"), now=1.0)
        call = ToolCall("call-fin", "ReadFinance", json.dumps({}))
        sessions.add_message(
            connection, "s-fin", Message("assistant", "", tool_calls=[call]), now=2.0
        )
        yield connection


def _chat_context(database: sqlite3.Connection, call_id: str = "call-fin") -> ToolContext:
    return ToolContext(
        "s-fin",
        MemoryStore(),
        database,
        clock=lambda: datetime(2026, 12, 16, 12, 0, tzinfo=UTC),
        run_state=RunContext(trigger="chat", tool_call_id=call_id),
        catalog=CatalogContext(
            offered=frozenset({"SendToUser", "ReadFinance", "ReadPortfolio", "ShowInfoCards"})
        ),
    )


def _clear_finance_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "PLAID_ACCESS_TOKEN",
        "PLAID_CLIENT_ID",
        "PLAID_SECRET",
        "COINBASE_API_KEY",
        "ALPACA_API_KEY",
        "ALPACA_API_SECRET",
    ):
        monkeypatch.delenv(key, raising=False)


def test_read_finance_and_portfolio_unconfigured_return_actionable_guidance(
    chat_db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_finance_env(monkeypatch)
    context = _chat_context(chat_db)

    spend_out = json.loads(asyncio.run(finance_cards._read_finance({}, context)))  # pyright: ignore[reportPrivateUsage] - direct unit check of handler guidance
    assert "error" in spend_out
    assert "Settings › Connectors" in spend_out["error"]
    assert "Mercury" in spend_out["error"]
    assert "Plaid" in spend_out["error"]

    port_out = json.loads(asyncio.run(finance_cards._read_portfolio({}, context)))  # pyright: ignore[reportPrivateUsage] - direct unit check of handler guidance
    assert "error" in port_out
    assert "Settings › Connectors" in port_out["error"]
    assert "Coinbase" in port_out["error"]
    assert "Alpaca" in port_out["error"]


def test_read_finance_with_plaid_mock_registers_card_and_sends_to_user(
    chat_db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_finance_env(monkeypatch)
    monkeypatch.setenv("PLAID_ACCESS_TOKEN", "access-token-1")
    monkeypatch.setenv("PLAID_CLIENT_ID", "client-1")
    monkeypatch.setenv("PLAID_SECRET", "secret-1")

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "accounts": [{"account_id": "a1", "name": "Chase Checking"}],
                "transactions": [
                    {
                        "merchant_name": f"Merchant {i}",
                        "amount": float(100 - i * 10),
                        "iso_currency_code": "USD",
                        "date": f"2026-12-1{i}",
                        "account_id": "a1",
                        "category": [f"Category {i}"],
                    }
                    for i in range(6)
                ],
            },
        )

    fs.set_transport(httpx.MockTransport(handler))
    try:
        context = _chat_context(chat_db, call_id="call-fin")
        out = json.loads(
            asyncio.run(finance_cards._read_finance({"period": "last_30_days"}, context))  # pyright: ignore[reportPrivateUsage] - tests ReadFinance handler directly with MockTransport
        )
    finally:
        fs.set_transport(None)

    assert out["privacy_note"] == FINANCE_PRIVACY_NOTE
    assert out["sources"] == ["Plaid"]
    assert out["total_display"] == "$450.00"
    assert out["card"]["kind"] == "finance_spend"
    assert len(out["card"]["categories"]) == 6
    assert len(out["card"]["default_selected_categories"]) == 5
    card_id = out["card_id"]
    assert isinstance(card_id, str) and len(card_id) == 5

    sent = json.loads(
        asyncio.run(
            send_to_user(
                {"content": "Here is your spending over the last 30 days.", "cards": [card_id]},
                _chat_context(chat_db, call_id="send-1"),
            )
        )
    )
    assert sent == {"sent": True}


def test_read_portfolio_with_plaid_coinbase_alpaca_mocks(
    chat_db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_finance_env(monkeypatch)
    monkeypatch.setenv("PLAID_ACCESS_TOKEN", "plaid-token")
    monkeypatch.setenv("PLAID_CLIENT_ID", "plaid-id")
    monkeypatch.setenv("PLAID_SECRET", "plaid-secret")
    monkeypatch.setenv("COINBASE_API_KEY", "cb-key")
    monkeypatch.setenv("ALPACA_API_KEY", "alp-key")
    monkeypatch.setenv("ALPACA_API_SECRET", "alp-sec")

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "plaid.com" in url:
            return httpx.Response(
                200,
                json={
                    "accounts": [
                        {
                            "name": "High Yield Savings",
                            "type": "depository",
                            "subtype": "savings",
                            "balances": {"current": 5000.0, "iso_currency_code": "USD"},
                        }
                    ]
                },
            )
        if "coinbase.com" in url:
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "name": "ETH Wallet",
                            "currency": {"code": "ETH"},
                            "native_balance": {"amount": "2500.00", "currency": "USD"},
                        }
                    ]
                },
            )
        if request.url.path == "/v2/account":
            return httpx.Response(200, json={"cash": "500.00", "currency": "USD"})
        if request.url.path == "/v2/positions":
            return httpx.Response(
                200,
                json=[
                    {
                        "symbol": "VOO",
                        "asset_class": "us_equity",
                        "market_value": "2000.00",
                        "unrealized_plpc": "0.10",
                    }
                ],
            )
        return httpx.Response(404)

    fs.set_transport(httpx.MockTransport(handler))
    try:
        out = json.loads(
            asyncio.run(
                finance_cards._read_portfolio(  # pyright: ignore[reportPrivateUsage] - tests ReadPortfolio handler directly with MockTransport
                    {"scope": "personal"}, _chat_context(chat_db)
                )
            )
        )
    finally:
        fs.set_transport(None)

    assert out["privacy_note"] == FINANCE_PRIVACY_NOTE
    assert out["total_display"] == "$10,000.00"
    assert out["sources"] == ["Plaid", "Coinbase", "Alpaca"]
    card = out["card"]
    assert card["kind"] == "portfolio"
    assert len(card["holdings"]) == 4
    assert round(sum(h["allocation_pct"] for h in card["holdings"]), 2) == 100.0
    assert isinstance(out["card_id"], str) and len(out["card_id"]) == 5


def test_read_finance_and_portfolio_with_connected_brex_and_mercury(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_mercury: FakeMercury,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_finance_env(monkeypatch)
    connect_brex(rpc, browser, fake_brex, _PRIYA_BREX)
    connect_finance(rpc, browser, fake_mercury, _PRIYA_MERCURY)

    fake_brex.answer(
        "list_expenses",
        {
            "items": [
                {
                    "id": "ex-1",
                    "merchant": {"raw_descriptor": "Figma", "mcc_description": "Software"},
                    "purchased_amount": {"amount": 45000, "currency": "USD"},
                    "purchased_at": "2026-12-14T12:00:00Z",
                }
            ]
        },
    )
    fake_mercury.answer(
        "listTransactions",
        {
            "transactions": [
                {
                    "id": "tx-out",
                    "amount": -1200.50,
                    "counterpartyName": "AWS",
                    "kind": "debitCardTransaction",
                    "postedAt": "2026-12-15T10:00:00Z",
                },
                {
                    "id": "tx-in",
                    "amount": 50000.0,
                    "counterpartyName": "Customer Wire",
                    "kind": "incomingDomesticWire",
                    "postedAt": "2026-12-15T11:00:00Z",
                },
            ]
        },
    )
    fake_mercury.answer(
        "getAccounts",
        {
            "accounts": [
                {
                    "id": "acc-checking",
                    "name": "Operating Checking",
                    "kind": "checking",
                    "currentBalance": 80000.0,
                }
            ]
        },
    )
    fake_mercury.answer(
        "getTreasury",
        {
            "accounts": [
                {
                    "id": "acc-treasury",
                    "name": "Mercury Treasury",
                    "kind": "treasury",
                    "currentBalance": 120000.0,
                }
            ]
        },
    )
    fake_brex.answer(
        "list_business_accounts",
        {
            "items": [
                {
                    "id": "ba-1",
                    "name": "Brex Cash",
                    "current_balance": {"amount": 5_000_000, "currency": "USD"},
                }
            ]
        },
    )

    spend_res, spend_step = run_tool(fake_openai, rpc, "ReadFinance", {"period": "last_30_days"})
    assert spend_step["ok"] is True
    assert spend_res["total_display"] == "$1,650.50"
    assert set(spend_res["sources"]) == {"Brex", "Mercury"}
    assert spend_res["privacy_note"] == FINANCE_PRIVACY_NOTE
    assert spend_res["card"]["kind"] == "finance_spend"
    assert len(spend_res["card"]["transactions"]) == 2

    port_res, port_step = run_tool(fake_openai, rpc, "ReadPortfolio", {"scope": "business"})
    assert port_step["ok"] is True
    assert port_res["total_display"] == "$250,000.00"
    assert set(port_res["sources"]) == {"Brex", "Mercury"}
    assert port_res["privacy_note"] == FINANCE_PRIVACY_NOTE
    assert port_res["card"]["kind"] == "portfolio"
    assert round(sum(h["allocation_pct"] for h in port_res["card"]["holdings"]), 2) == 100.0


def test_show_info_cards_accepts_finance_spend_and_portfolio_and_enforces_limits(
    chat_db: sqlite3.Connection,
) -> None:
    context = _chat_context(chat_db)

    ok_raw = show_info_cards({"cards": [_SPEND_CARD, _PORTFOLIO_CARD]}, context)
    assert json.loads(ok_raw)["shown"] == 2

    shown = cards_shown({"cards": [_SPEND_CARD, _PORTFOLIO_CARD]})
    assert len(shown) == 2

    payload = InfoCardsShownPayload.model_validate({"tool_call_id": "c1", "cards": shown})
    assert isinstance(payload.cards[0], FinanceSpendCard)
    assert isinstance(payload.cards[1], PortfolioCard)

    too_many_filters: JsonObject = {
        **_SPEND_CARD,
        "default_selected_categories": ["c1", "c2", "c3", "c4", "c5", "c6"],
    }
    err_filters = json.loads(show_info_cards({"cards": [too_many_filters]}, context))
    assert "error" in err_filters
    assert cards_shown({"cards": [too_many_filters]}) == []

    bad_currency: JsonObject = {**_SPEND_CARD, "currency": "US1"}
    assert "error" in json.loads(show_info_cards({"cards": [bad_currency]}, context))

    empty_title: JsonObject = {**_SPEND_CARD, "title": "   "}
    assert "error" in json.loads(show_info_cards({"cards": [empty_title]}, context))

    empty_period: JsonObject = {**_SPEND_CARD, "period": ""}
    assert "error" in json.loads(show_info_cards({"cards": [empty_period]}, context))


def test_fallback_line_renders_crisp_markdown_for_finance_spend_and_portfolio() -> None:
    spend_line = fallback_line(_SPEND_CARD)
    assert spend_line == (
        "- Monthly Spending Breakdown · Last 30 days · $4,250.00 · "
        "Software & SaaS ($2,100.00), Travel ($1,450.00), Meals ($700.00)"
    )

    spend_with_url = fallback_line(
        {
            **_SPEND_CARD,
            "currency": "JPY",
            "total_minor": 15800,
            "categories": [
                {"id": "food", "name": "Dining", "amount_minor": 15800, "transaction_count": 2}
            ],
            "url": "https://app.mercury.com/transactions",
        }
    )
    assert spend_with_url == (
        "- [Monthly Spending Breakdown](https://app.mercury.com/transactions) · "
        "Last 30 days · ¥15,800 · Dining (¥15,800)"
    )

    portfolio_line = fallback_line(_PORTFOLIO_CARD)
    assert portfolio_line == (
        "- Portfolio Snapshot · As of 2026-12-16 · $125,000.00 · +4.8% 30d · "
        "Operating Checking ($75,000.00, 60.0%), VOO · S&P 500 ETF ($50,000.00, 40.0%)"
    )


def test_toolsets_and_subagent_manifests_include_read_finance_and_read_portfolio() -> None:
    names = registered_names()
    assert {"ReadFinance", "ReadPortfolio"} <= names
    assert unplaced(names) == frozenset()

    assert {"ReadFinance", "ReadPortfolio"} <= set(TOOLSETS["chat"])
    assert {"ReadFinance", "ReadPortfolio"} <= set(TOOLSETS["financial"])
    assert not {"ReadFinance", "ReadPortfolio"} & set(TOOLSETS["round"])

    for kind in ("executor", "knowledgeWork"):
        manifest = subagent_manifest(kind)
        assert {"ReadFinance", "ReadPortfolio"} <= manifest.gives
    readonly_exec = subagent_manifest("executor", readonly=True)
    assert {"ReadFinance", "ReadPortfolio"} <= readonly_exec.gives
