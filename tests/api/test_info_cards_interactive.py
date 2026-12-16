"""Interactive travel, dining, maps, and events info cards: validation, WS round-trip, and
dual Markdown fallbacks."""

import json
from typing import Any

import pytest

from atlas.api.contracts.info_cards import (
    EventCard,
    FlightCard,
    HotelCard,
    InfoCardsShownPayload,
    PlaceCard,
    ReservationCard,
)
from atlas.tools import discovery
from atlas.tools.info_card_ids import restates
from atlas.tools.info_cards import cards_shown
from atlas.tools.sent_message import fallback_line
from atlas.tools.toolsets import SHOW_INFO_CARDS
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

_TINY_PNG = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

_RICH_PLACE: Json = {
    "kind": "place",
    "name": "Tartine Bakery",
    "category": "Bakery",
    "location": "Mission District, San Francisco",
    "rating": 4.7,
    "price_level": "$$",
    "note": "Famous country loaf",
    "url": "https://tartinebakery.com/san-francisco/bakery",
    "detail": {
        "coordinates": {"lat": 37.7614, "lng": -122.4241},
        "address": "600 Guerrero St, San Francisco, CA 94110",
        "phone": "(415) 487-2600",
        "open_now": True,
        "hours": ["Mon-Sun: 7:30 AM - 5:00 PM"],
    },
}

_RICH_FLIGHT: Json = {
    "kind": "flight",
    "route": "SFO to JFK",
    "airline": "Delta DL 402",
    "departure": "Thu Dec 17, 8:15 AM",
    "arrival": "4:45 PM",
    "stops": "Nonstop",
    "price": "$389",
    "confirmation": None,
    "url": "https://www.delta.com/us/en/flight-status",
    "fare": {
        "summary": "Main Cabin",
        "carry_on": "1 carry-on included",
        "change_fee": "Free changes",
        "refund_policy": "eCredit only",
        "void_window": "24-hour free void",
    },
    "booking": {
        "offer_id": "off_00009htYpSCXrwaB9DnUm0",
        "booking_ref": None,
        "voidable": True,
        "bookable": True,
    },
}

_RICH_HOTEL: Json = {
    "kind": "hotel",
    "name": "The Ludlow Hotel",
    "location": "Lower East Side, New York",
    "dates": "Dec 17-19 (2 nights)",
    "price": "$310/night",
    "rating": 4.6,
    "confirmation": None,
    "url": "https://ludlowhotel.com/",
    "stay": {
        "total_price": "$692 total",
        "nights": 2,
        "cancellation": "Free cancellation until Dec 15",
        "rebook_savings": "Save $45 vs current rate",
        "photos": ["King loft bedroom with skyline view", _TINY_PNG],
    },
}

_RICH_RESERVATION: Json = {
    "kind": "reservation",
    "venue": "Balthazar",
    "when": "Fri Dec 18 at 7:30 PM",
    "category": "Dining",
    "party_size": "Party of 4",
    "location": "SoHo, New York",
    "confirmation": None,
    "url": "https://balthazarny.com/",
    "availability": {
        "party_size": 4,
        "platform": "Resy",
        "slots": ["6:30 PM", "7:15 PM", "7:30 PM", "8:45 PM", "9:30 PM"],
    },
}

_RICH_EVENT: Json = {
    "kind": "event",
    "title": "Dune: Messiah",
    "venue": "AMC Metreon 16",
    "url": "https://www.amctheatres.com/movie-theatres/san-francisco/amc-metreon-16",
    "date": "Fri Dec 18",
    "rating": "PG-13",
    "runtime": "2h 28m",
    "director": "Denis Villeneuve",
    "synopsis": "Paul Atreides faces the political fallout of his ascension.",
    "cast": ["Timothee Chalamet", "Zendaya", "Florence Pugh"],
    "showtimes": [
        {
            "time": "4:00 PM",
            "format": "IMAX",
            "booking_url": "https://www.amctheatres.com/showtimes/101",
        },
        {
            "time": "7:15 PM",
            "format": "Dolby Cinema",
            "booking_url": "https://www.amctheatres.com/showtimes/102",
        },
        {
            "time": "10:15 PM",
            "format": None,
            "booking_url": None,
        },
        {
            "time": "11:00 PM",
            "format": "IMAX",
            "booking_url": "https://www.amctheatres.com/showtimes/104",
        },
    ],
}


@pytest.fixture
def streaming_info_cards(streaming_chat: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        discovery, "CHAT_ALWAYS_SENT", discovery.CHAT_ALWAYS_SENT | {SHOW_INFO_CARDS}
    )


def _submit_cards(rpc: Rpc, fake_openai: FakeOpenAI, cards: list[Json]) -> tuple[str, list[Json]]:
    fake_openai.reply(ToolCall(SHOW_INFO_CARDS, {"cards": cards}, call_id="show"))
    fake_openai.reply("Here are your options.")
    session = rpc.call("session.create")["session_id"]
    return session, rpc.submit(session, "Plan my evening.")


def _tool_output(fake_openai: FakeOpenAI) -> dict[str, Any]:
    [result] = [
        item["output"]
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "show"
    ]
    return json.loads(result)


def test_wire_contract_models_validate_all_rich_cards() -> None:
    payload = InfoCardsShownPayload.model_validate(
        {
            "tool_call_id": "call_1",
            "cards": [
                _RICH_PLACE,
                _RICH_FLIGHT,
                _RICH_HOTEL,
                _RICH_RESERVATION,
                _RICH_EVENT,
            ],
        }
    )
    assert isinstance(payload.cards[0], PlaceCard)
    assert payload.cards[0].detail is not None
    assert payload.cards[0].detail.coordinates is not None
    assert payload.cards[0].detail.coordinates.lat == 37.7614

    assert isinstance(payload.cards[1], FlightCard)
    assert payload.cards[1].fare is not None
    assert payload.cards[1].booking is not None
    assert payload.cards[1].booking.voidable is True

    assert isinstance(payload.cards[2], HotelCard)
    assert payload.cards[2].stay is not None
    assert payload.cards[2].stay.nights == 2

    assert isinstance(payload.cards[3], ReservationCard)
    assert payload.cards[3].availability is not None
    assert payload.cards[3].availability.platform == "Resy"

    assert isinstance(payload.cards[4], EventCard)
    assert len(payload.cards[4].showtimes) == 4


@pytest.mark.usefixtures("streaming_info_cards")
@pytest.mark.parametrize(
    ("lat", "lng"),
    [(95.0, -122.4), (-90.1, 0.0), (37.7, 181.0), (37.7, -180.5)],
)
def test_place_geopoint_out_of_bounds_is_rejected(
    rpc: Rpc, fake_openai: FakeOpenAI, lat: float, lng: float
) -> None:
    bad_place = {
        **_RICH_PLACE,
        "detail": {**_RICH_PLACE["detail"], "coordinates": {"lat": lat, "lng": lng}},
    }
    _submit_cards(rpc, fake_openai, [bad_place])
    assert "error" in _tool_output(fake_openai)
    assert cards_shown({"cards": [bad_place]}) == []


@pytest.mark.usefixtures("streaming_info_cards")
@pytest.mark.parametrize(
    "photo",
    [
        "https://cdn.example.com/lobby.jpg",
        "http://images.example.com/room.png",
        "//cdn.example.com/pool.webp",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
    ],
)
def test_hotel_stay_rejects_remote_and_unsafe_photo_urls(
    rpc: Rpc, fake_openai: FakeOpenAI, photo: str
) -> None:
    bad_hotel = {
        **_RICH_HOTEL,
        "stay": {**_RICH_HOTEL["stay"], "photos": [photo]},
    }
    _submit_cards(rpc, fake_openai, [bad_hotel])
    assert "error" in _tool_output(fake_openai)
    assert cards_shown({"cards": [bad_hotel]}) == []


def test_hotel_stay_caps_photos_at_12() -> None:
    twelve_ok = {
        **_RICH_HOTEL,
        "stay": {**_RICH_HOTEL["stay"], "photos": [f"Photo {i}" for i in range(12)]},
    }
    thirteen_bad = {
        **_RICH_HOTEL,
        "stay": {**_RICH_HOTEL["stay"], "photos": [f"Photo {i}" for i in range(13)]},
    }
    assert len(cards_shown({"cards": [twelve_ok]})) == 1
    assert cards_shown({"cards": [thirteen_bad]}) == []


def test_event_card_accepts_96_showtimes_and_rejects_97_or_bad_booking_url() -> None:
    ninety_six = [
        {
            "time": f"{i // 4:02d}:{(i % 4) * 15:02d}",
            "format": "Standard",
            "booking_url": f"https://tickets.example.com/slot/{i}",
        }
        for i in range(96)
    ]
    valid_event = {**_RICH_EVENT, "showtimes": ninety_six}
    shown = cards_shown({"cards": [valid_event]})
    assert len(shown) == 1
    assert len(shown[0]["showtimes"]) == 96

    too_many = {**_RICH_EVENT, "showtimes": [*ninety_six, {"time": "23:59"}]}
    assert cards_shown({"cards": [too_many]}) == []

    bad_url = {
        **_RICH_EVENT,
        "showtimes": [{"time": "7:00 PM", "booking_url": "javascript:alert(1)"}],
    }
    assert cards_shown({"cards": [bad_url]}) == []


def test_quiet_chat_ws_and_history_round_trip_all_rich_cards(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    all_rich = [_RICH_PLACE, _RICH_FLIGHT, _RICH_HOTEL, _RICH_RESERVATION, _RICH_EVENT]
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "ShowInfoCards",
                "arguments": {"cards": all_rich},
            },
            call_id="show_rich",
        )
    )
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here are your travel options.", "end_turn": True})
    )
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Show me places, flights, hotels, dining, and movies.")
    [live_shown] = [event["payload"] for event in events if event["type"] == "info_cards.shown"]
    assert live_shown["tool_call_id"] == "show_rich"
    assert live_shown["cards"] == all_rich

    history = rpc.call("session.history", {"session_id": session})["messages"]
    [stored] = [
        part for message in history for part in message["parts"] if part["kind"] == "info_cards"
    ]
    assert stored["tool_call_id"] == "show_rich"
    assert stored["cards"] == all_rich


@pytest.mark.usefixtures("streaming_info_cards")
def test_streaming_chat_tool_complete_and_history_round_trip_rich_cards(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    all_rich = [_RICH_PLACE, _RICH_FLIGHT, _RICH_HOTEL, _RICH_RESERVATION, _RICH_EVENT]
    session, events = _submit_cards(rpc, fake_openai, all_rich)
    [complete] = [
        event["payload"]
        for event in events
        if event["type"] == "tool.complete" and event["payload"]["tool_call_id"] == "show"
    ]
    assert complete["ok"]
    assert complete["info_cards"] == all_rich

    history = rpc.call("session.history", {"session_id": session})["messages"]
    [stored_step] = [
        part
        for message in history
        for part in message["parts"]
        if part["kind"] == "tool" and part["tool_call_id"] == "show"
    ]
    assert stored_step["info_cards"] == all_rich


def test_fallback_line_formats_all_card_kinds_cleanly() -> None:
    place_line = fallback_line(_RICH_PLACE)
    assert place_line == (
        "- [Tartine Bakery](https://tartinebakery.com/san-francisco/bakery) · "
        "Mission District, San Francisco · 4.7/5 · $$ · "
        "600 Guerrero St, San Francisco, CA 94110 · Open now"
    )

    flight_line = fallback_line(_RICH_FLIGHT)
    assert flight_line == (
        "- [SFO to JFK](https://www.delta.com/us/en/flight-status) · Delta DL 402 · "
        "Thu Dec 17, 8:15 AM -> 4:45 PM · $389 · Nonstop · Main Cabin"
    )

    hotel_line = fallback_line(_RICH_HOTEL)
    assert hotel_line == (
        "- [The Ludlow Hotel](https://ludlowhotel.com/) · Lower East Side, New York · "
        "$692 total (2 nights) · 4.6/5 · Free cancellation until Dec 15"
    )

    reservation_line = fallback_line(_RICH_RESERVATION)
    assert reservation_line == (
        "- [Balthazar](https://balthazarny.com/) · Fri Dec 18 at 7:30 PM · SoHo, New York · "
        "Party of 4 · Resy: 6:30 PM, 7:15 PM, 7:30 PM, 8:45 PM (+1 more)"
    )

    event_line = fallback_line(_RICH_EVENT)
    assert event_line == (
        "- [Dune: Messiah](https://www.amctheatres.com/movie-theatres/san-francisco/amc-metreon-16)"
        " · AMC Metreon 16 · Fri Dec 18 · PG-13 · 2h 28m · "
        "4:00 PM (IMAX), 7:15 PM (Dolby Cinema), 10:15 PM (+1 more)"
    )

    assert (
        fallback_line(
            {
                "kind": "product",
                "name": "Headset",
                "price": "$219.00",
                "seller": "Amazon",
                "url": "https://amazon.com/dp/1",
            }
        )
        == "- [Headset](https://amazon.com/dp/1) · $219.00 · Amazon"
    )
    assert (
        fallback_line(
            {
                "kind": "shipment",
                "item": "Demo kit",
                "carrier": "UPS",
                "status": "Out for delivery",
                "url": "https://ups.com/track/1",
            }
        )
        == "- [Demo kit](https://ups.com/track/1) · UPS · Out for delivery"
    )
    assert (
        fallback_line(
            {
                "kind": "headline",
                "title": "Acme Series C",
                "source": "TechCrunch",
                "url": "https://techcrunch.com/acme",
            }
        )
        == "- [Acme Series C](https://techcrunch.com/acme) · TechCrunch"
    )


def test_info_card_ids_restates_checks_event_booking_url_and_venue_names() -> None:
    assert restates(
        "Grab tickets at https://www.amctheatres.com/showtimes/101 tonight.", [_RICH_EVENT]
    )
    assert restates("- Balthazar at 7:30 PM", [_RICH_RESERVATION])
    assert not restates("I found a great dinner spot and movie for tonight.", [_RICH_EVENT])
