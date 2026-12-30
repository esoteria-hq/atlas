"""Markdown fallback formatting for structured info cards."""

import pytest

from atlas.tools.sent_message import fallback_line


@pytest.mark.parametrize("location", [None, ""])
def test_place_fallback_does_not_duplicate_address_when_location_is_empty(
    location: str | None,
) -> None:
    card = {
        "kind": "place",
        "name": "Tartine Bakery",
        "location": location,
        "rating": 4.7,
        "detail": {"address": "600 Guerrero St, San Francisco", "open_now": True},
    }

    line = fallback_line(card)

    assert line == "- Tartine Bakery · 600 Guerrero St, San Francisco · 4.7/5 · Open now"


def test_place_fallback_keeps_distinct_location_and_address() -> None:
    card = {
        "kind": "place",
        "name": "Tartine Bakery",
        "location": "Mission District",
        "detail": {"address": "600 Guerrero St, San Francisco"},
    }

    line = fallback_line(card)

    assert line == "- Tartine Bakery · Mission District · 600 Guerrero St, San Francisco"
