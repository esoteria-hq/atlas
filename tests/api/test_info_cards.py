"""Info cards in a chat that Atlas shows with ShowInfoCards: the products and
shipments it found, shown as cards under its reply with Open to the page it read. Nothing to
approve; a card with no web page to open is refused, and so is a headline, which shows by the id
the tool that found the story gave (tests/api/test_info_card_ids.py)."""

import json

import pytest

from atlas.tools import discovery
from atlas.tools.toolsets import SHOW_INFO_CARDS
from tests.api.rpc import Json, Rpc
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

_HEADLINE = {
    "kind": "headline",
    "title": "Acme raises $40M Series C",
    "source": "TechCrunch",
    "url": "https://techcrunch.com/2026/11/03/acme-series-c/",
    "published_at": "2026-11-03T06:00:00Z",
    "why": "Acme is in your pipeline ($22,500)",
}
_PRODUCT = {
    "kind": "product",
    "name": "Jabra Evolve2 65 headset",
    "price": "$219.00",
    "seller": "Amazon",
    "rating": 4.6,
    "availability": "in stock",
    "url": "https://www.amazon.com/dp/B07Z8WBQXZ",
}
_SHIPMENT = {
    "kind": "shipment",
    "item": "Demo kit to Dana at Acme",
    "carrier": "UPS",
    "status": "Out for delivery",
    "arrival": "today by 7 PM",
    "url": "https://www.ups.com/track?tracknum=1Z999AA10123456784",
}
_PLACE = {
    "kind": "place",
    "name": "Tartine Bakery",
    "category": "Cafe",
    "location": "Mission District, San Francisco",
    "rating": 4.7,
    "price_level": "$$",
    "note": "Open until 5 PM",
    "url": "https://tartinebakery.com/san-francisco/bakery",
}
_FLIGHT = {
    "kind": "flight",
    "route": "SFO to JFK",
    "airline": "Delta DL 402",
    "departure": "Thu Dec 17, 8:15 AM",
    "arrival": "4:45 PM",
    "stops": "Nonstop",
    "price": "$389",
    "confirmation": "Conf #K8P4M2",
    "url": "https://www.delta.com/us/en/flight-status",
}
_HOTEL = {
    "kind": "hotel",
    "name": "The Ludlow Hotel",
    "location": "Lower East Side, New York",
    "dates": "Dec 17-19 (2 nights)",
    "price": "$310/night",
    "rating": 4.6,
    "confirmation": "Conf #HTL-9921",
    "url": "https://ludlowhotel.com/",
}
_RESERVATION = {
    "kind": "reservation",
    "venue": "Balthazar",
    "when": "Fri Dec 18 at 7:30 PM",
    "category": "Dining",
    "party_size": "Party of 4",
    "location": "SoHo, New York",
    "confirmation": "Conf #RES-4410",
    "url": "https://balthazarny.com/",
}


@pytest.fixture
def streaming_info_cards(streaming_chat: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        discovery, "CHAT_ALWAYS_SENT", discovery.CHAT_ALWAYS_SENT | {SHOW_INFO_CARDS}
    )


def _shown(rpc: Rpc, fake_openai: FakeOpenAI, cards: list[Json]) -> tuple[str, list[Json]]:
    fake_openai.reply(ToolCall(SHOW_INFO_CARDS, {"cards": cards}, call_id="show"))
    fake_openai.reply("Here's what I found.")
    session = rpc.call("session.create")["session_id"]
    return session, rpc.submit(session, "Any news on Acme, and where's Dana's demo kit?")


def _step(events: list[Json]) -> Json:
    [complete] = [
        event["payload"]
        for event in events
        if event["type"] == "tool.complete" and event["payload"]["tool_call_id"] == "show"
    ]
    return complete


def _stored_step(rpc: Rpc, session: str) -> Json:
    messages = rpc.call("session.history", {"session_id": session})["messages"]
    [step] = [
        part
        for message in messages
        for part in message["parts"]
        if part["kind"] == "tool" and part["tool_call_id"] == "show"
    ]
    return step


@pytest.mark.usefixtures("streaming_info_cards")
def test_atlas_shows_a_product_and_a_shipment_under_its_reply(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    shown = [_PRODUCT, _PLACE, _FLIGHT, _HOTEL, _RESERVATION, _SHIPMENT]
    session, events = _shown(rpc, fake_openai, shown)

    live = _step(events)
    assert live["ok"]
    assert live["info_cards"] == shown
    assert _stored_step(rpc, session)["info_cards"] == shown
    assert events[-1]["payload"]["text"] == "Here's what I found."


@pytest.mark.usefixtures("streaming_info_cards")
def test_a_card_without_a_web_page_to_open_is_refused_and_nothing_is_shown(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    for url in ("javascript:alert(1)", "file:///Users/dana/tracking.html", "techcrunch.com/acme"):
        session, events = _shown(rpc, fake_openai, [_PRODUCT, {**_SHIPMENT, "url": url}])

        live = _step(events)
        assert not live["ok"]
        assert live["info_cards"] == []
        assert _stored_step(rpc, session)["info_cards"] == []
        [result] = [
            item["output"]
            for item in fake_openai.requests[-1]["input"]
            if item.get("type") == "function_call_output" and item.get("call_id") == "show"
        ]
        assert "web page" in json.loads(result)["error"]


@pytest.mark.usefixtures("streaming_info_cards")
def test_a_headline_written_by_the_model_is_refused_for_the_card_id_its_tool_gave(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    session, events = _shown(rpc, fake_openai, [_HEADLINE, _PRODUCT])

    live = _step(events)
    assert not live["ok"]
    assert live["info_cards"] == []
    assert _stored_step(rpc, session)["info_cards"] == []
    [result] = [
        item["output"]
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "show"
    ]
    assert "A headline shows by its card id" in json.loads(result)["error"]


def test_quiet_chat_publishes_info_cards_without_revealing_its_steps(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool",
            {
                "namespace": "atlas",
                "toolName": "ShowInfoCards",
                "arguments": {"cards": [_PRODUCT]},
            },
            call_id="show",
        )
    )
    fake_openai.reply(ToolCall("SendToUser", {"content": "I found a headset.", "end_turn": True}))
    session = rpc.call("session.create")["session_id"]

    events = rpc.submit(session, "Find me a headset.")
    assert not {"tool.start", "tool.complete"} & {event["type"] for event in events}
    [shown] = [event["payload"] for event in events if event["type"] == "info_cards.shown"]
    assert (shown["tool_call_id"], shown["cards"]) == ("show", [_PRODUCT])

    history = rpc.call("session.history", {"session_id": session})["messages"]
    [stored] = [
        part for message in history for part in message["parts"] if part["kind"] == "info_cards"
    ]
    assert (stored["tool_call_id"], stored["cards"]) == ("show", [_PRODUCT])
