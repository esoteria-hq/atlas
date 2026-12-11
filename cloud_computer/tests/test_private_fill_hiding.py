"""What a private fill typed is in no answer however the page shows it: a field's own live value
is left out of a snapshot however short (a three-digit security code), and a number the page
groups by spaces is hidden as well as one written whole. No picture is taken while the page
still shows it: a value under four characters only as a whole field or address value, a longer
one anywhere, and its digits however grouped but not inside a longer number."""

import json

import pytest
from fastapi.testclient import TestClient

from cloud_computer.answer_hiding import HIDDEN, redact
from tests import page_view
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


@pytest.mark.parametrize(
    ("kind", "value", "button", "status"),
    [
        ("security_code", "731", "Show it inside other words", 200),
        ("security_code", "731", "Copy it whole", 409),
        ("card_number", NUMBER, "Show it grouped", 409),
        ("card_number", NUMBER, "Show it after a digit", 200),
        ("card_number", NUMBER, "Show it before a digit", 200),
    ],
)
def test_a_picture_waits_while_the_page_still_shows_a_value_typed_privately(
    service: TestClient, pages: str, kind: str, value: str, button: str, status: int
) -> None:
    page = opened(service, f"{pages}/private-shown.html")
    fill(
        service,
        pages,
        {"id": "code", "kind": kind, "target": {"label": "Security code"}, "value": value},
    )
    ref = page_view.ref(str(page["snapshot"]), "button", button)
    evidence = service.post("/browser/evidence", json={**OWNER, "ref": ref})
    assert evidence.status_code == 200, evidence.json()
    clicked = service.post(
        "/browser/click", json={**OWNER, "ref": ref, "expected_evidence": evidence.json()["digest"]}
    )
    assert clicked.status_code == 200, clicked.json()

    picture = service.post("/browser/picture", json=OWNER)

    assert picture.status_code == status, picture.json() if status == 200 else picture.text[:300]
    if status == 409:
        assert "may still show a secret" in picture.json()["error"]


def test_every_split_otp_box_hides_its_digit_in_snapshots(service: TestClient, pages: str) -> None:
    opened(service, f"{pages}/private-code-split.html")

    receipt = fill(
        service,
        pages,
        {"id": "code", "kind": "otp", "target": {"label": "Verification code"}, "value": "482913"},
    )
    snapshot = service.post("/browser/snapshot", json=OWNER)

    assert receipt["fields"][0]["status"] == "filled"
    assert snapshot.status_code == 200, snapshot.json()
    text = snapshot.json()["snapshot"]
    for digit in "482913":
        assert f'value="{digit}"' not in text
        assert f"value={digit}" not in text
    assert "482913" not in text
