"""Polymarket discovery and dated evidence through public source RPCs and chat."""

from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc
from tests.api.slack_chat import run_tool
from tests.fakes.fake_openai import FakeOpenAI


def _events(order: str | None, ascending: str | None) -> list[dict[str, Any]]:
    """Gamma answers oldest first unless asked to order (docs.polymarket.com, /events)."""
    listed: list[dict[str, Any]] = [
        {
            "id": "12",
            "slug": "old-quiet-question",
            "title": "Old quiet question?",
            "active": True,
            "closed": False,
            "volume24hr": 3.5,
            "markets": [],
        },
        {
            "id": "51",
            "slug": "launch-in-october",
            "title": "Launch in October?",
            "active": True,
            "closed": False,
            "volume24hr": 91000.25,
            "updatedAt": "2026-10-01T12:00:00Z",
            "markets": [
                {
                    "id": "61",
                    "conditionId": "0x" + "a" * 64,
                    "slug": "launch-in-october",
                    "question": "Launch by October 31?",
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "outcomes": '["Yes","No"]',
                    "outcomePrices": '["0.4","0.6"]',
                    "clobTokenIds": '["7001","7002"]',
                    "liquidity": "1000",
                    "umaResolutionStatus": "proposed",
                    "updatedAt": "2026-10-01T12:00:00Z",
                }
            ],
        },
    ]
    if order == "volume24hr":
        listed.sort(key=lambda item: float(item["volume24hr"]), reverse=ascending != "true")
    return listed


@pytest.fixture
def market_browser(fake_openai: FakeOpenAI):
    def answer(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert "authorization" not in request.headers
        if request.url.host == "clob.polymarket.com":
            assert request.url.path == "/book"
            assert request.url.params["token_id"] == "7001"
            return httpx.Response(
                200,
                json={
                    "market": "0x" + "a" * 64,
                    "asset_id": "7001",
                    "timestamp": "1759320000000",
                    # Polymarket lists bids lowest first and asks highest first: the best
                    # bid and ask are the last entries (docs.polymarket.com, order books).
                    "bids": [
                        {"price": "0.01", "size": "500"},
                        {"price": "0.2", "size": "40"},
                        {"price": "0.38", "size": "15"},
                        {"price": "0.39", "size": "10"},
                    ],
                    "asks": [
                        {"price": "0.99", "size": "800"},
                        {"price": "0.7", "size": "30"},
                        {"price": "0.42", "size": "25"},
                        {"price": "0.41", "size": "20"},
                    ],
                    "last_trade_price": "0.4",
                },
            )
        assert request.url.host == "gamma-api.polymarket.com"
        if request.url.path == "/markets/61":
            return httpx.Response(
                200,
                json={
                    "id": "61",
                    "conditionId": "0x" + "a" * 64,
                    "outcomes": '["Yes","No"]',
                    "outcomePrices": '["0.4","0.6"]',
                    "clobTokenIds": '["7001","7002"]',
                    "closed": False,
                    "enableOrderBook": True,
                },
            )
        if request.url.path.startswith("/events/"):
            return httpx.Response(
                200,
                json={
                    "id": "51",
                    "slug": "closed-launch",
                    "title": "Closed launch",
                    "closed": True,
                    "active": False,
                    "updatedAt": "2026-09-01T10:00:00Z",
                    "markets": [],
                },
            )
        assert request.url.path == "/events"
        return httpx.Response(
            200,
            json=_events(request.url.params.get("order"), request.url.params.get("ascending"))[
                : int(request.url.params["limit"])
            ],
        )

    providers = Providers(public_http=httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    with rep_client(
        create_app(
            providers=providers,
            openai=fake_openai.client(),
            learn_your_voice=False,
        )
    ) as browser:
        yield browser


def test_public_market_discovery_keeps_event_market_and_token_identities(
    market_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with market_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        source = next(s for s in rpc.call("research.sources")["sources"] if s["id"] == "polymarket")
        assert source["enabled"] is False
        assert source["available"] is True
        rpc.call("research.enable", {"source": "polymarket", "enabled": True})
        result = run_tool(fake_openai, rpc, "ListPolymarketEvents", {"limit": 1})
        event = result["events"][0]
        assert event["id"] == "51"
        assert event["url"] == "https://polymarket.com/event/launch-in-october"
        market = event["markets"][0]
        assert market["id"] == "61"
        assert market["condition_id"] == "0x" + "a" * 64
        assert market["outcomes"][0] == {"name": "Yes", "token_id": "7001", "price": "0.4"}
        assert market["updated_at"] == "2026-10-01T12:00:00Z"
        assert market["resolution_status"] == "proposed"
        assert "not a verified fact" in result["coverage"]
        assert result["untrusted"]
        rpc.call("research.enable", {"source": "polymarket", "enabled": False})
        assert "error" in run_tool(fake_openai, rpc, "ListPolymarketEvents", {})


def test_market_detail_preserves_closed_state_and_refuses_wrong_event_identity(
    market_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with market_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "polymarket", "enabled": True})
        result = run_tool(fake_openai, rpc, "ReadPolymarketItem", {"kind": "event", "id": "51"})
        assert result["event"]["closed"] is True
        assert result["event"]["active"] is False
        assert result["event"]["updated_at"] == "2026-09-01T10:00:00Z"
        wrong = run_tool(fake_openai, rpc, "ReadPolymarketItem", {"kind": "event", "id": "52"})
        assert "inconsistent" in wrong["error"].lower()
        bad = run_tool(
            fake_openai, rpc, "ReadPolymarketItem", {"kind": "event", "id": "https://localhost"}
        )
        assert "numeric" in bad["error"]


def test_dated_order_book_is_bound_to_a_market_and_outcome_token(
    market_browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    with market_browser.websocket_connect("/ws") as websocket:
        rpc = Rpc(websocket)
        rpc.call("research.enable", {"source": "polymarket", "enabled": True})
        result = run_tool(
            fake_openai,
            rpc,
            "ReadPolymarketOrderBook",
            {"market_id": "61", "token_id": "7001", "limit": 2},
        )
        assert result["market_id"] == "61"
        assert result["token_id"] == "7001"
        assert result["condition_id"] == "0x" + "a" * 64
        assert result["snapshot_at"] == "2025-10-01T12:00:00+00:00"
        assert result["stale"] is True
        assert result["bids"] == [
            {"price": "0.39", "size": "10"},
            {"price": "0.38", "size": "15"},
        ]
        assert result["asks"] == [
            {"price": "0.41", "size": "20"},
            {"price": "0.42", "size": "25"},
        ]
        assert result["levels_truncated"] is True
        assert result["availability"] == "available"
        wrong = run_tool(
            fake_openai, rpc, "ReadPolymarketOrderBook", {"market_id": "61", "token_id": "9999"}
        )
        assert "outcome" in wrong["error"].lower()
