"""What a private fill typed is in no answer however the page shows it: a field's own live value
is left out of a snapshot however short (a three-digit security code), and a number the page
groups by spaces is hidden as well as one written whole."""

import json

from fastapi.testclient import TestClient

from cloud_computer.answer_hiding import HIDDEN, redact
from tests.test_private_fill import OWNER, fill, opened

NUMBER = "4242424242424242"
CODE = "737"


def test_a_card_typed_in_is_in_no_snapshot_however_short_or_grouped(
    service: TestClient, pages: str
) -> None:
    url = f"{pages}/private-card.html"
    opened(service, url)
    card_group = pages.rsplit(":", 1)[1][-4:]

    receipt = fill(
        service,
        pages,
        {
            "id": "number",
            "kind": "card_number",
            "target": {"label": "Card number"},
            "value": card_group * 4,
        },
        {
            "id": "code",
            "kind": "security_code",
            "target": {"label": "Security code"},
            "value": CODE,
        },
    )
    snapshot = service.post("/browser/snapshot", json=OWNER)

    assert [each["status"] for each in receipt["fields"]] == ["filled", "filled"]
    assert snapshot.status_code == 200, snapshot.json()
    answer = snapshot.json()
    assert answer.pop("url") == url
    text = answer["snapshot"]
    assert "Paying with [hidden]" in text
    assert card_group not in json.dumps(answer)
    assert CODE not in text


def test_a_held_value_is_hidden_as_a_web_address_and_grouped_digits_write_it() -> None:
    held = {"dana+acme@example.com", NUMBER}
    text = (
        "?email=dana%2Bacme%40example.com&card=4242-4242-4242-4242 "
        "or 4242\\u00a04242 4242 4242, but not 4242 4242 4242 42 nor 2026"
    )

    assert redact(text, held) == (
        f"?email={HIDDEN}&card={HIDDEN} or {HIDDEN}, but not 4242 4242 4242 42 nor 2026"
    )


def test_a_held_value_shorter_than_four_characters_stays_in_the_text() -> None:
    assert redact("Order 737 ships in 737 days", {CODE}) == "Order 737 ships in 737 days"


def test_a_held_value_inside_a_longer_one_hides_the_longer_one_whole() -> None:
    held = {"dana", "dana-pass-2031"}

    assert redact("user dana, password dana-pass-2031", held) == f"user {HIDDEN}, password {HIDDEN}"
