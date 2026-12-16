"""Offline unit tests for env-gated travel and places providers (Google Places + Duffel)."""

import asyncio
import json
from collections.abc import Iterator
from typing import Any

import httpx
import pytest

from atlas.api.contracts.info_cards import FlightCard as WireFlightCard
from atlas.api.contracts.info_cards import PlaceCard as WirePlaceCard
from atlas.integrations.travel_providers import (
    FlightSearchOptions,
    TravelProviderError,
    TravelProviderStatus,
    provider_status,
    search_flights,
    search_places,
    set_transport,
    transport,
)


@pytest.fixture(autouse=True)
def _reset_transport() -> Iterator[None]:
    set_transport(None)
    yield
    set_transport(None)


def test_provider_status_reflects_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    monkeypatch.delenv("DUFFEL_API_KEY", raising=False)
    assert provider_status() == TravelProviderStatus(
        google_places_configured=False, duffel_configured=False
    )

    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "gp-test-key")
    monkeypatch.setenv("DUFFEL_API_KEY", "duffel-test-key")
    assert provider_status() == TravelProviderStatus(
        google_places_configured=True, duffel_configured=True
    )


def test_missing_keys_raise_unconfigured_error_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GOOGLE_PLACES_API_KEY", raising=False)
    monkeypatch.delenv("DUFFEL_API_KEY", raising=False)

    with pytest.raises(TravelProviderError) as places_err:
        asyncio.run(search_places("Tartine Bakery"))
    assert places_err.value.configured is False
    assert "GOOGLE_PLACES_API_KEY" in str(places_err.value)

    with pytest.raises(TravelProviderError) as flights_err:
        asyncio.run(search_flights("SFO", "JFK", "2026-12-17"))
    assert flights_err.value.configured is False
    assert "DUFFEL_API_KEY" in str(flights_err.value)


def test_search_places_normalizes_google_places_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "gp-secret-key")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["api_key"] = request.headers.get("x-goog-api-key")
        captured["field_mask"] = request.headers.get("x-goog-fieldmask")
        captured["body"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "places": [
                    {
                        "id": "ChIJ123",
                        "displayName": {"text": "Tartine Bakery"},
                        "primaryTypeDisplayName": {"text": "Bakery"},
                        "shortFormattedAddress": "Mission District, San Francisco",
                        "formattedAddress": "600 Guerrero St, San Francisco, CA 94110",
                        "googleMapsUri": "https://maps.google.com/?cid=12345",
                        "rating": 4.7,
                        "priceLevel": "PRICE_LEVEL_MODERATE",
                        "editorialSummary": {"text": "Iconic sourdough and pastries."},
                        "location": {"latitude": 37.7614, "longitude": -122.4241},
                        "nationalPhoneNumber": "(415) 487-2600",
                        "currentOpeningHours": {
                            "openNow": True,
                            "weekdayDescriptions": [
                                "Monday: 7:30 AM - 5:00 PM",
                                "Tuesday: 7:30 AM - 5:00 PM",
                            ],
                        },
                    }
                ]
            },
        )

    mock = httpx.MockTransport(handler)
    set_transport(mock)
    assert transport() is mock

    cards = asyncio.run(
        search_places(
            "Tartine Bakery",
            lat=37.76,
            lng=-122.42,
            radius_m=2500.0,
            max_results=3,
        )
    )

    assert captured["url"] == "https://places.googleapis.com/v1/places:searchText"
    assert captured["api_key"] == "gp-secret-key"
    assert "places.location" in str(captured["field_mask"])
    assert captured["body"] == {
        "textQuery": "Tartine Bakery",
        "maxResultCount": 3,
        "locationBias": {
            "circle": {"center": {"latitude": 37.76, "longitude": -122.42}, "radius": 2500.0}
        },
    }

    assert len(cards) == 1
    card = cards[0]
    assert card.kind == "place"
    assert card.name == "Tartine Bakery"
    assert card.category == "Bakery"
    assert card.location == "Mission District, San Francisco"
    assert card.rating == 4.7
    assert card.price_level == "$$"
    assert card.note == "Iconic sourdough and pastries."
    assert card.detail is not None
    assert card.detail.coordinates is not None
    assert (card.detail.coordinates.lat, card.detail.coordinates.lng) == (37.7614, -122.4241)
    assert card.detail.address == "600 Guerrero St, San Francisco, CA 94110"
    assert card.detail.phone == "(415) 487-2600"
    assert card.detail.open_now is True
    assert len(card.detail.hours) == 2

    wire = WirePlaceCard.model_validate(card.model_dump(mode="json"))
    assert wire.name == "Tartine Bakery"


_DUFFEL_OFFERS_RESPONSE: dict[str, Any] = {
    "data": {
        "offers": [
            {
                "id": "off_nonstop_1",
                "total_amount": "389.00",
                "total_currency": "USD",
                "owner": {"name": "Delta Air Lines"},
                "conditions": {
                    "change_before_departure": {
                        "allowed": True,
                        "penalty_amount": None,
                        "penalty_currency": None,
                    },
                    "refund_before_departure": {"allowed": False},
                },
                "slices": [
                    {
                        "origin": {"iata_code": "SFO"},
                        "destination": {"iata_code": "JFK"},
                        "fare_brand_name": "Main Cabin",
                        "segments": [
                            {
                                "departing_at": "2026-12-17T08:15:00",
                                "arriving_at": "2026-12-17T16:45:00",
                                "marketing_carrier": {"iata_code": "DL"},
                                "marketing_carrier_flight_number": "402",
                                "passengers": [
                                    {
                                        "cabin_class_marketing_name": "Economy",
                                        "baggages": [{"type": "carry_on", "quantity": 1}],
                                    }
                                ],
                            }
                        ],
                    }
                ],
            },
            {
                "id": "off_one_stop_2",
                "total_amount": "295.00",
                "total_currency": "USD",
                "owner": {"name": "United Airlines"},
                "conditions": {
                    "change_before_departure": {
                        "allowed": True,
                        "penalty_amount": "75.00",
                        "penalty_currency": "USD",
                    },
                    "refund_before_departure": {
                        "allowed": True,
                        "penalty_amount": None,
                    },
                },
                "slices": [
                    {
                        "origin": {"iata_code": "SFO"},
                        "destination": {"iata_code": "JFK"},
                        "segments": [
                            {
                                "departing_at": "2026-12-17T09:00:00",
                                "arriving_at": "2026-12-17T12:30:00",
                                "marketing_carrier": {"iata_code": "UA"},
                                "marketing_carrier_flight_number": "210",
                                "passengers": [{"baggages": []}],
                            },
                            {
                                "departing_at": "2026-12-17T13:45:00",
                                "arriving_at": "2026-12-17T19:15:00",
                                "marketing_carrier": {"iata_code": "UA"},
                                "marketing_carrier_flight_number": "512",
                            },
                        ],
                    }
                ],
            },
        ]
    }
}


def test_search_flights_normalizes_duffel_offers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DUFFEL_API_KEY", "duffel_live_test")
    captured: dict[str, object] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["auth"] = request.headers.get("authorization")
        captured["version"] = request.headers.get("duffel-version")
        captured["body"] = json.loads(request.content)
        return httpx.Response(201, json=_DUFFEL_OFFERS_RESPONSE)

    set_transport(httpx.MockTransport(handler))
    cards = asyncio.run(
        search_flights(
            "sfo",
            "jfk",
            "2026-12-17",
            options=FlightSearchOptions(return_date="2026-12-20", passengers=2, max_results=5),
        )
    )

    assert captured["url"] == "https://api.duffel.com/air/offer_requests?return_offers=true"
    assert captured["auth"] == "Bearer duffel_live_test"
    assert captured["version"] == "v2"
    assert captured["body"] == {
        "data": {
            "slices": [
                {"origin": "SFO", "destination": "JFK", "departure_date": "2026-12-17"},
                {"origin": "JFK", "destination": "SFO", "departure_date": "2026-12-20"},
            ],
            "passengers": [{"type": "adult"}, {"type": "adult"}],
        }
    }

    assert len(cards) == 2
    first, second = cards
    assert first.route == "SFO to JFK"
    assert first.airline == "Delta Air Lines DL 402"
    assert first.stops == "Nonstop"
    assert first.price == "$389.00"
    assert first.fare is not None
    assert first.fare.summary == "Main Cabin"
    assert first.fare.carry_on == "1 carry-on included"
    assert first.fare.change_fee == "Free change"
    assert first.fare.refund_policy == "Non-refund"
    assert first.fare.void_window == "24-hour free void"
    assert first.booking is not None
    assert first.booking.offer_id == "off_nonstop_1"
    assert first.booking.voidable is True
    assert first.booking.bookable is True

    assert second.stops == "1 stop"
    assert second.fare is not None
    assert second.fare.change_fee == "$75.00 change fee"
    assert second.fare.refund_policy == "Free refund"

    wire = WireFlightCard.model_validate(first.model_dump(mode="json"))
    assert wire.booking is not None
    assert wire.booking.offer_id == "off_nonstop_1"


@pytest.mark.parametrize(
    ("status_code", "expected_retryable"),
    [(401, False), (429, True), (503, True)],
)
def test_provider_http_errors_map_retryability(
    monkeypatch: pytest.MonkeyPatch, status_code: int, expected_retryable: bool
) -> None:
    monkeypatch.setenv("GOOGLE_PLACES_API_KEY", "gp-key")
    set_transport(httpx.MockTransport(lambda _req: httpx.Response(status_code, text="error")))

    with pytest.raises(TravelProviderError) as err:
        asyncio.run(search_places("coffee"))
    assert err.value.configured is True
    assert err.value.status == status_code
    assert err.value.retryable is expected_retryable
