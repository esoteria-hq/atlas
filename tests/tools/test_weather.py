"""Behavior tests for the direct Open-Meteo weather integration and `GetWeather` tool."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from atlas.integrations import weather as weather_api
from atlas.memory.store import MemoryStore
from atlas.source_evidence import FROM_THE_WEB
from atlas.store.db import connect
from atlas.tools import discovery, registry, toolsets
from atlas.tools.registry import CatalogContext, ToolContext
from atlas.tools.tool_effects import parallel_safe

NOW = datetime(2026, 12, 28, 21, 0, tzinfo=UTC)


class _Clock:
    def __init__(self, start: datetime = NOW) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


_GEO_MV = {
    "results": [
        {
            "name": "Mountain View",
            "latitude": 37.3861,
            "longitude": -122.0839,
            "country": "United States",
            "admin1": "California",
            "timezone": "America/Los_Angeles",
        }
    ]
}

_FORECAST_MV = {
    "latitude": 37.3861,
    "longitude": -122.0839,
    "timezone": "America/Los_Angeles",
    "current": {
        "time": "2026-12-28T13:00",
        "temperature_2m": 11.7,
        "apparent_temperature": 10.2,
        "relative_humidity_2m": 88,
        "precipitation": 2.4,
        "weather_code": 63,
        "wind_speed_10m": 18.5,
        "is_day": 1,
    },
    "daily": {
        "time": ["2026-12-28", "2026-12-29"],
        "weather_code": [63, 2],
        "temperature_2m_max": [13.9, 14.4],
        "temperature_2m_min": [8.1, 7.2],
        "precipitation_sum": [12.5, 0.0],
        "precipitation_probability_max": [95, 15],
        "sunrise": ["2026-12-28T07:22", "2026-12-29T07:22"],
        "sunset": ["2026-12-28T16:58", "2026-12-29T16:59"],
        "uv_index_max": [1.8, 2.6],
        "wind_speed_10m_max": [28.0, 14.0],
    },
    "hourly": {
        "time": ["2026-12-28T13:00", "2026-12-28T14:00", "2026-12-28T15:00"],
        "temperature_2m": [11.7, 12.4, 12.1],
        "precipitation_probability": [95, 85, 70],
        "weather_code": [63, 61, 3],
        "is_day": [1, 1, 1],
    },
}


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as opened:
        yield opened


@pytest.fixture(autouse=True)
def clear_weather_cache() -> None:
    weather_api.clear_cache()


def _context(database: sqlite3.Connection, clock: _Clock) -> ToolContext:
    return ToolContext(
        database=database,
        memory=MemoryStore(),
        session_id="weather-session",
        clock=clock,
        catalog=CatalogContext(offered=frozenset({"GetWeather"})),
    )


def _call_weather(args: dict[str, Any], ctx: ToolContext) -> dict[str, Any]:
    outcome = asyncio.run(
        registry.dispatch("GetWeather", json.dumps(args), ctx, offered=frozenset({"GetWeather"}))
    )
    return json.loads(outcome.output)


def _mock_open_meteo(
    seen: list[httpx.Request],
    *,
    geo: dict[str, Any] = _GEO_MV,
    forecast: dict[str, Any] = _FORECAST_MV,
    forecast_status: int = 200,
) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "geocoding-api.open-meteo.com":
            return httpx.Response(200, json=geo)
        if request.url.host == "api.open-meteo.com":
            return httpx.Response(forecast_status, json=forecast)
        return httpx.Response(404)

    return httpx.MockTransport(handle)


def test_get_weather_geocodes_postal_code_returns_forecast_and_caches(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.Request] = []
    monkeypatch.setattr(weather_api, "transport", lambda: _mock_open_meteo(seen))
    clock = _Clock()
    ctx = _context(database, clock)

    payload = _call_weather({"location": "94040", "days": 2}, ctx)

    assert payload["provider"] == "open-meteo"
    assert payload["cached"] is False
    assert payload["untrusted"] == FROM_THE_WEB
    assert payload["location"]["name"] == "Mountain View"
    assert payload["location"]["region"] == "California"
    assert payload["location"]["country"] == "United States"
    assert payload["location"]["timezone"] == "America/Los_Angeles"
    assert payload["current"]["condition"] == "Moderate rain"
    assert payload["current"]["temperature_c"] == 11.7
    assert payload["current"]["temperature_f"] == 53.1
    assert payload["current"]["humidity_pct"] == 88
    assert len(payload["daily"]) == 2
    assert payload["daily"][0]["date"] == "2026-12-28"
    assert payload["daily"][0]["sunrise"] == "2026-12-28T07:22"
    assert payload["daily"][0]["sunset"] == "2026-12-28T16:58"
    assert payload["daily"][0]["precipitation_probability_pct"] == 95
    assert payload["daily"][1]["condition"] == "Partly cloudy"
    assert len(seen) == 2

    clock.advance(60.0)
    cached = _call_weather({"location": " 94040 ", "days": 2}, ctx)
    assert cached["cached"] is True
    assert len(seen) == 2

    fresh = _call_weather({"location": "94040", "days": 2, "fresh": True}, ctx)
    assert fresh["cached"] is False
    assert len(seen) == 4


def test_get_weather_uses_coordinates_without_geocoding(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.Request] = []
    monkeypatch.setattr(weather_api, "transport", lambda: _mock_open_meteo(seen))
    ctx = _context(database, _Clock())

    payload = _call_weather({"latitude": 37.3861, "longitude": -122.0839}, ctx)

    assert len(seen) == 1
    assert seen[0].url.host == "api.open-meteo.com"
    assert payload["location"]["latitude"] == 37.3861
    assert payload["current"]["temperature_c"] == 11.7


def test_get_weather_handles_comma_qualified_city_fallback(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.host == "geocoding-api.open-meteo.com":
            if request.url.params.get("name") == "Mountain View, California":
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "name": "Mountain View",
                            "latitude": 35.8684,
                            "longitude": -92.1177,
                            "country": "United States",
                            "admin1": "Arkansas",
                            "timezone": "America/Chicago",
                        },
                        *_GEO_MV["results"],
                    ]
                },
            )
        return httpx.Response(200, json=_FORECAST_MV)

    monkeypatch.setattr(weather_api, "transport", lambda: httpx.MockTransport(handle))
    ctx = _context(database, _Clock())

    payload = _call_weather({"location": "Mountain View, California", "days": 2}, ctx)

    assert payload["location"]["region"] == "California"
    assert payload["location"]["timezone"] == "America/Los_Angeles"


def test_get_weather_handles_unknown_location_upstream_errors_and_validation(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[httpx.Request] = []
    monkeypatch.setattr(weather_api, "transport", lambda: _mock_open_meteo(seen, geo={}))
    ctx = _context(database, _Clock())

    missing = _call_weather({"location": "Atlantis99999"}, ctx)
    assert "error" in missing
    assert "Atlantis99999" in missing["error"]

    monkeypatch.setattr(
        weather_api, "transport", lambda: _mock_open_meteo(seen, forecast_status=503)
    )
    down = _call_weather({"location": "Mountain View"}, ctx)
    assert "error" in down

    no_place = _call_weather({}, ctx)
    assert "error" in no_place

    secret = _call_weather({"location": "sk-ant-api03-AbCdEfGhIjKlMnOpQrStUvWxYz123456"}, ctx)
    assert "Refused:" in secret["error"]


def test_get_weather_is_parallel_safe_and_eager_in_chat_toolsets() -> None:
    assert parallel_safe("GetWeather", {"location": "Mountain View"}) is True
    assert "GetWeather" in toolsets.tools_in("chat")
    assert "GetWeather" in toolsets.tools_in("direct_chat")
    assert "GetWeather" in toolsets.tools_in("child")
    assert "GetWeather" in toolsets.tools_in("routine")
    assert "GetWeather" in discovery.CHAT_ALWAYS_SENT
    assert "GetWeather" in discovery.DIRECT_CHAT_ALWAYS_SENT
    assert "GetWeather" in discovery.CORE


def test_get_weather_registers_weather_card_in_teammate_chat_and_surfaces_in_direct_chat(
    database: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    from atlas.api.history import info_cards as extract_info_cards
    from atlas.store import info_card_ids as stored_ids
    from atlas.store import sessions as session_store
    from atlas.tools.sent_message import fallback_line

    session_store.create_session(
        database, "weather-teammate-session", source="chat", model="test", now=NOW.timestamp()
    )

    seen: list[httpx.Request] = []
    monkeypatch.setattr(weather_api, "transport", lambda: _mock_open_meteo(seen))

    direct_ctx = _context(database, _Clock())
    direct_payload = _call_weather({"location": "94040", "days": 2}, direct_ctx)
    assert direct_payload["card_id"] is None
    assert direct_payload["card"]["kind"] == "weather"
    assert direct_payload["card"]["location"] == "Mountain View"
    assert len(direct_payload["card"]["hourly"]) == 3
    assert len(direct_payload["card"]["daily"]) == 2
    assert "SendToUser cards" not in direct_payload["message"]

    direct_cards = extract_info_cards(
        "GetWeather", {"location": "94040"}, output=json.dumps(direct_payload)
    )
    assert len(direct_cards) == 1
    assert direct_cards[0].kind == "weather"
    assert direct_cards[0].location == "Mountain View"

    teammate_ctx = ToolContext(
        database=database,
        memory=MemoryStore(),
        session_id="weather-teammate-session",
        clock=_Clock(),
        catalog=CatalogContext(offered=frozenset({"GetWeather", toolsets.SEND_TO_USER})),
    )
    teammate_outcome = asyncio.run(
        registry.dispatch(
            "GetWeather",
            json.dumps({"location": "94040", "days": 2}),
            teammate_ctx,
            offered=frozenset({"GetWeather", toolsets.SEND_TO_USER}),
        )
    )
    teammate_payload = json.loads(teammate_outcome.output)
    card_id = teammate_payload["card_id"]
    assert isinstance(card_id, str) and card_id
    assert card_id in teammate_payload["message"]
    registered = stored_ids.find(database, "weather-teammate-session", card_id)
    assert registered is not None
    assert registered.card["kind"] == "weather"
    assert (
        extract_info_cards("GetWeather", {"location": "94040"}, output=teammate_outcome.output)
        == []
    )
    assert fallback_line(teammate_payload["card"]) == (
        "- Mountain View, California · Moderate rain · 11.7°C (53.1°F)"
    )
