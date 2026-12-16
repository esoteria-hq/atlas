"""Optional env-gated travel and places API adapters (Google Places New + Duffel Flights).

Both providers are opt-in via environment variables (`GOOGLE_PLACES_API_KEY`, `DUFFEL_API_KEY`) and
never crash when unconfigured: `provider_status()` reports availability, and calls raise
`TravelProviderError(..., configured=False)`. HTTP calls go through `bounded_http.response` and
`check_research()`, with a swappable `transport()` / `set_transport(...)` hook for offline tests.
"""

import asyncio
import os
from collections.abc import AsyncGenerator, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, cast
from urllib.parse import quote_plus

import httpx

from atlas.authority import check_research
from atlas.info_card_shapes import (
    FlightBookingRef,
    FlightCard,
    FlightFare,
    GeoPoint,
    PlaceCard,
    PlaceDetail,
)
from atlas.integrations.bounded_http import response as bounded_response
from atlas.integrations.errors import ProviderError
from atlas.integrations.json_shapes import json_object, json_objects

_TIMEOUT = httpx.Timeout(30.0, connect=10.0)
_SECONDS = 30
_PLACES_ENDPOINT = "https://places.googleapis.com/v1/places:searchText"
_DUFFEL_ENDPOINT = "https://api.duffel.com/air/offer_requests?return_offers=true"
_PLACES_FIELD_MASK = ",".join(
    (
        "places.id",
        "places.displayName",
        "places.primaryTypeDisplayName",
        "places.formattedAddress",
        "places.shortFormattedAddress",
        "places.googleMapsUri",
        "places.websiteUri",
        "places.rating",
        "places.priceLevel",
        "places.editorialSummary",
        "places.location",
        "places.nationalPhoneNumber",
        "places.regularOpeningHours",
        "places.currentOpeningHours",
    )
)
_PRICE_LEVELS: dict[str, str] = {
    "PRICE_LEVEL_FREE": "Free",
    "PRICE_LEVEL_INEXPENSIVE": "$",
    "PRICE_LEVEL_MODERATE": "$$",
    "PRICE_LEVEL_EXPENSIVE": "$$$",
    "PRICE_LEVEL_VERY_EXPENSIVE": "$$$$",
}
_CURRENCY_SYMBOLS: dict[str, str] = {"USD": "$", "EUR": "€", "GBP": "£"}

_custom_transport: httpx.AsyncBaseTransport | None = None
_shared_client: tuple[asyncio.AbstractEventLoop, httpx.AsyncClient] | None = None


@dataclass(frozen=True)
class TravelProviderStatus:
    """Which optional env-gated travel providers have keys configured."""

    google_places_configured: bool
    duffel_configured: bool


@dataclass(frozen=True)
class FlightSearchOptions:
    """Optional parameters for a Duffel flight search."""

    return_date: str | None = None
    passengers: int = 1
    max_results: int = 5


class TravelProviderError(Exception):
    """Failure from a travel or places provider, including missing env configuration."""

    def __init__(
        self,
        message: str,
        *,
        configured: bool = True,
        retryable: bool = False,
        status: int | None = None,
    ) -> None:
        super().__init__(message)
        self.configured = configured
        self.retryable = retryable
        self.status = status


def transport() -> httpx.AsyncBaseTransport | None:
    """Return the active custom httpx transport, or None to use the real network."""
    return _custom_transport


def set_transport(custom: httpx.AsyncBaseTransport | None) -> None:
    """Swap the httpx transport used by travel providers (pass None to restore default)."""
    global _custom_transport
    _custom_transport = custom


def provider_status() -> TravelProviderStatus:
    """Report which optional env-gated travel providers are currently configured."""
    return TravelProviderStatus(
        google_places_configured=bool(os.environ.get("GOOGLE_PLACES_API_KEY", "").strip()),
        duffel_configured=bool(os.environ.get("DUFFEL_API_KEY", "").strip()),
    )


@asynccontextmanager
async def _http_client() -> AsyncGenerator[httpx.AsyncClient]:
    """Reuse a shared AsyncClient on the running loop; use a scoped client for custom transports."""
    global _shared_client
    custom = transport()
    if custom is not None:
        async with httpx.AsyncClient(timeout=_TIMEOUT, transport=custom) as client:
            yield client
        return
    loop = asyncio.get_running_loop()
    if _shared_client is None or _shared_client[0] is not loop or _shared_client[1].is_closed:
        _shared_client = (loop, httpx.AsyncClient(timeout=_TIMEOUT))
    yield _shared_client[1]


async def _post_json(
    provider_name: str, url: str, headers: dict[str, str], payload: dict[str, Any]
) -> dict[str, Any]:
    async with _http_client() as http:
        try:
            check_research()
            async with asyncio.timeout(_SECONDS):
                response = await bounded_response(
                    http, http.build_request("POST", url, headers=headers, json=payload)
                )
        except (httpx.TimeoutException, TimeoutError):
            raise TravelProviderError(
                f"{provider_name} did not answer in time. Try again in a moment.", retryable=True
            ) from None
        except ProviderError as error:
            raise TravelProviderError(str(error)) from None
        except httpx.HTTPError:
            raise TravelProviderError(
                f"Atlas could not reach {provider_name}. Try again in a moment.", retryable=True
            ) from None
    status = response.status_code
    if status not in (200, 201):
        raise TravelProviderError(
            _refusal(provider_name, status),
            retryable=status == 429 or status >= 500,
            status=status,
        )
    try:
        parsed: object = response.json()
    except ValueError:
        raise TravelProviderError(f"Atlas could not read {provider_name}'s answer.") from None
    if not isinstance(parsed, dict):
        raise TravelProviderError(f"Atlas could not read {provider_name}'s answer.")
    return cast(dict[str, Any], parsed)


def _refusal(provider_name: str, status: int) -> str:
    if status in (401, 403):
        return f"{provider_name} refused the API key (HTTP {status})."
    if status == 429:
        return f"{provider_name} rate-limited the request. Try again in a moment."
    if status in (400, 422):
        return f"{provider_name} rejected the search parameters (HTTP {status})."
    return f"{provider_name} returned an error (HTTP {status})."


def _require_key(env_name: str, provider_name: str) -> str:
    key = os.environ.get(env_name, "").strip()
    if not key:
        raise TravelProviderError(
            f"{provider_name} is not configured: set {env_name}.", configured=False
        )
    return key


def _as_float(value: object) -> float | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        return float(value)
    return None


def _as_bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _text_of(value: object) -> str | None:
    text = json_object(value).get("text")
    return str(text).strip() if isinstance(text, str) and text.strip() else None


def _place_detail(raw: Mapping[str, Any]) -> PlaceDetail:
    loc = json_object(raw.get("location"))
    lat = _as_float(loc.get("latitude"))
    lng = _as_float(loc.get("longitude"))
    coords = GeoPoint(lat=lat, lng=lng) if lat is not None and lng is not None else None
    current_hours = json_object(raw.get("currentOpeningHours"))
    regular_hours = json_object(raw.get("regularOpeningHours"))
    open_now = _as_bool(current_hours.get("openNow"))
    if open_now is None:
        open_now = _as_bool(regular_hours.get("openNow"))
    weekday_raw = current_hours.get("weekdayDescriptions") or regular_hours.get(
        "weekdayDescriptions"
    )
    hours = (
        [str(line) for line in cast(list[object], weekday_raw) if isinstance(line, str) and line]
        if isinstance(weekday_raw, list)
        else []
    )
    address = raw.get("formattedAddress")
    phone = raw.get("nationalPhoneNumber")
    return PlaceDetail(
        coordinates=coords,
        address=str(address) if isinstance(address, str) and address else None,
        phone=str(phone) if isinstance(phone, str) and phone else None,
        open_now=open_now,
        hours=hours,
    )


def _normalize_place(raw: Mapping[str, Any], fallback_query: str) -> PlaceCard | None:
    name = _text_of(raw.get("displayName"))
    if not name:
        return None
    category = _text_of(raw.get("primaryTypeDisplayName")) or "Place"
    location = (
        str(
            raw.get("shortFormattedAddress") or raw.get("formattedAddress") or fallback_query
        ).strip()
        or fallback_query
    )
    url = str(raw.get("googleMapsUri") or raw.get("websiteUri") or "").strip()
    if not url:
        url = f"https://www.google.com/maps/search/?api=1&query={quote_plus(name)}"
    price_key = str(raw.get("priceLevel") or "")
    return PlaceCard(
        name=name,
        category=category,
        location=location,
        url=url,
        rating=_as_float(raw.get("rating")),
        price_level=_PRICE_LEVELS.get(price_key),
        note=_text_of(raw.get("editorialSummary")),
        detail=_place_detail(raw),
    )


async def search_places(
    query: str,
    *,
    lat: float | None = None,
    lng: float | None = None,
    radius_m: float = 5000.0,
    max_results: int = 5,
) -> list[PlaceCard]:
    """Search Google Places (New) and return normalized `PlaceCard` models with `PlaceDetail`."""
    key = _require_key("GOOGLE_PLACES_API_KEY", "Google Places")
    count = max(1, min(max_results, 20))
    body: dict[str, Any] = {"textQuery": query, "maxResultCount": count}
    if lat is not None and lng is not None:
        body["locationBias"] = {
            "circle": {"center": {"latitude": lat, "longitude": lng}, "radius": float(radius_m)}
        }
    headers = {"X-Goog-Api-Key": key, "X-Goog-FieldMask": _PLACES_FIELD_MASK}
    answer = await _post_json("Google Places", _PLACES_ENDPOINT, headers, body)
    cards = [
        card
        for entry in json_objects(answer.get("places"))
        if (card := _normalize_place(entry, query)) is not None
    ]
    return cards[:count]


def _format_money(amount: object, currency: object) -> str | None:
    if not isinstance(amount, str) or not amount.strip():
        return None
    code = str(currency or "").strip().upper()
    symbol = _CURRENCY_SYMBOLS.get(code)
    if symbol:
        return f"{symbol}{amount.strip()}"
    return f"{code} {amount.strip()}".strip()


def _baggage_summary(segment: Mapping[str, Any]) -> str | None:
    passengers = json_objects(segment.get("passengers"))
    if not passengers:
        return None
    baggages = json_objects(passengers[0].get("baggages"))
    carry_on = next((bag for bag in baggages if bag.get("type") == "carry_on"), None)
    if carry_on is None:
        return None
    qty = carry_on.get("quantity")
    if isinstance(qty, int) and qty > 0:
        return f"{qty} carry-on included"
    return "No carry-on included"


def _condition_text(condition: Mapping[str, Any], verb: str) -> str | None:
    allowed = condition.get("allowed")
    if allowed is False:
        return f"Non-{verb}"
    if allowed is True:
        penalty = _format_money(condition.get("penalty_amount"), condition.get("penalty_currency"))
        return f"{penalty} {verb} fee" if penalty else f"Free {verb}"
    return None


def _flight_fare(offer: Mapping[str, Any], first_slice: Mapping[str, Any]) -> FlightFare:
    fare_brand = str(first_slice.get("fare_brand_name") or "").strip()
    segments = json_objects(first_slice.get("segments"))
    first_seg = segments[0] if segments else {}
    passengers = json_objects(first_seg.get("passengers"))
    cabin = str(passengers[0].get("cabin_class_marketing_name") or "").strip() if passengers else ""
    summary = fare_brand or cabin or "Standard Fare"
    conditions = json_object(offer.get("conditions"))
    change_text = _condition_text(json_object(conditions.get("change_before_departure")), "change")
    refund_text = _condition_text(json_object(conditions.get("refund_before_departure")), "refund")
    return FlightFare(
        summary=summary,
        carry_on=_baggage_summary(first_seg),
        change_fee=change_text,
        refund_policy=refund_text,
        void_window="24-hour free void",
    )


def _normalize_offer(offer: Mapping[str, Any], origin: str, destination: str) -> FlightCard | None:
    offer_id = str(offer.get("id") or "").strip()
    slices = json_objects(offer.get("slices"))
    if not offer_id or not slices:
        return None
    first_slice = slices[0]
    segments = json_objects(first_slice.get("segments"))
    if not segments:
        return None
    orig_code = str(json_object(first_slice.get("origin")).get("iata_code") or origin).upper()
    dest_code = str(
        json_object(first_slice.get("destination")).get("iata_code") or destination
    ).upper()
    route = f"{orig_code} to {dest_code}"
    owner_name = str(json_object(offer.get("owner")).get("name") or "").strip()
    first_seg, last_seg = segments[0], segments[-1]
    carrier = json_object(first_seg.get("marketing_carrier"))
    flight_num = str(first_seg.get("marketing_carrier_flight_number") or "").strip()
    carrier_code = str(carrier.get("iata_code") or "").strip()
    code_part = f"{carrier_code} {flight_num}".strip() if flight_num else ""
    airline = " ".join(
        part for part in (owner_name or str(carrier.get("name") or ""), code_part) if part
    )
    stops_count = max(0, len(segments) - 1)
    stops = (
        "Nonstop" if stops_count == 0 else f"{stops_count} stop{'' if stops_count == 1 else 's'}"
    )
    return FlightCard(
        route=route,
        airline=airline or "Airline",
        departure=str(first_seg.get("departing_at") or ""),
        url=f"https://app.duffel.com/offers/{offer_id}",
        arrival=str(last_seg.get("arriving_at") or "") or None,
        stops=stops,
        price=_format_money(offer.get("total_amount"), offer.get("total_currency")),
        confirmation=None,
        fare=_flight_fare(offer, first_slice),
        booking=FlightBookingRef(offer_id=offer_id, booking_ref=None, voidable=True, bookable=True),
    )


async def search_flights(
    origin: str,
    destination: str,
    departure_date: str,
    *,
    options: FlightSearchOptions | None = None,
) -> list[FlightCard]:
    """Search Duffel flight offers and return normalized `FlightCard` models with fare and offer
    booking metadata."""
    key = _require_key("DUFFEL_API_KEY", "Duffel flights")
    opts = options or FlightSearchOptions()
    slices: list[dict[str, str]] = [
        {
            "origin": origin.strip().upper(),
            "destination": destination.strip().upper(),
            "departure_date": departure_date.strip(),
        }
    ]
    if opts.return_date:
        slices.append(
            {
                "origin": destination.strip().upper(),
                "destination": origin.strip().upper(),
                "departure_date": opts.return_date.strip(),
            }
        )
    pax_count = max(1, min(opts.passengers, 9))
    body: dict[str, Any] = {
        "data": {
            "slices": slices,
            "passengers": [{"type": "adult"} for _ in range(pax_count)],
        }
    }
    headers = {
        "Authorization": f"Bearer {key}",
        "Duffel-Version": "v2",
        "Accept": "application/json",
    }
    answer = await _post_json("Duffel flights", _DUFFEL_ENDPOINT, headers, body)
    offers = json_objects(json_object(answer.get("data")).get("offers"))
    limit = max(1, min(opts.max_results, 20))
    cards = [
        card
        for offer in offers
        if (card := _normalize_offer(offer, origin, destination)) is not None
    ]
    return cards[:limit]
