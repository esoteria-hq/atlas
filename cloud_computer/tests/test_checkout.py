"""Fill and pay: the service types a one-time card into a recorded checkout's card fields itself,
clicks its recorded pay button and says how it went; the card's number never leaves the call."""

import logging
import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from cloud_computer import browser_private_input, private_fill
from cloud_computer.app import create_app
from cloud_computer.checkout import CHANGED, LEFT_SITE, NO_FIELDS, UNCHECKED
from cloud_computer.keys import hash_of
from tests import page_view
from tests.conftest import KEY

type Json = dict[str, Any]

OWNER = {"session_id": "buyer", "task_id": "buy-saastr-ticket", "trigger": "chat"}
NUMBER = "4242424242424242"
CVC = "7319"
CARD: Json = {
    "number": NUMBER,
    "expiry_month": 4,
    "expiry_year": 2031,
    "cvc": CVC,
    "name": "Priya Rao",
    "billing_address": {
        "line1": "1 Market St",
        "city": "San Francisco",
        "region": "CA",
        "postal_code": "94105",
        "country": "US",
    },
}


def open_checkout(service: TestClient, url: str) -> Json:
    page = service.post("/browser/navigate", json={**OWNER, "url": url})
    assert page.status_code == 200, page.json()
    return page.json()


def ref_of(page: Json, text: str) -> int:
    return page_view.ref(str(page["snapshot"]), "button", text)


def recorded(service: TestClient, ref: int) -> str:
    evidence = service.post("/browser/evidence", json={**OWNER, "ref": ref})
    assert evidence.status_code == 200, evidence.json()
    return str(evidence.json()["digest"])


def fill_and_pay(service: TestClient, ref: int, digest: str, card: Json = CARD) -> Json:
    response = service.post(
        "/browser/fill-and-pay",
        json={**OWNER, "ref": ref, "expected_evidence": digest, "card": card},
    )
    assert response.status_code == 200, response.json()
    assert NUMBER not in response.text
    return response.json()


def test_card_fields_on_the_page_are_filled_and_the_pay_button_clicked(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed"
    snapshot = str(paid["page"]["snapshot"])
    assert "Paid $20.00 with the card ending 4242 (16 digits)" in snapshot
    assert "expiring 04/31, for Priya Rao at 94105" in snapshot
    assert "security code matched" in snapshot
    assert paid["picture"]


def test_the_pointer_glides_onto_pay_before_its_click(service: TestClient, pages: str) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    moves = re.search(r"(\d+) pointer moves before Pay", str(paid["page"]["snapshot"]))
    assert moves, paid["page"]["snapshot"]
    assert int(moves[1]) >= 8


def test_a_pointer_that_cant_glide_onto_pay_still_clicks_it(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def stuck(*_: object) -> None:
        raise RuntimeError("The pointer couldn't move.")

    monkeypatch.setattr(browser_private_input, "glide_onto", stuck)
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed", paid


def test_card_fields_inside_a_same_origin_frame_are_filled(service: TestClient, pages: str) -> None:
    page = open_checkout(service, f"{pages}/checkout-frame.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed", paid
    snapshot = str(paid["page"]["snapshot"])
    assert "card ending 4242 (16 digits), expiring 4/2031; security code matched" in snapshot


def test_card_fields_in_a_cross_origin_frame_are_filled_and_paid(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout-cross-origin.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed", paid
    snapshot = str(paid["page"]["snapshot"])
    assert "card ending 4242 (16 digits), expiring 4/2031; security code matched" in snapshot


def test_card_fields_across_split_cross_origin_iframes_are_filled_and_cleared_on_decline(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout-split-frames.html")
    pay = ref_of(page, "Pay $20.00")

    declined = fill_and_pay(service, pay, recorded(service, pay), DECLINED)

    assert declined["outcome"] == "declined", declined
    assert declined["detail"] == "Your card was declined."
    after = service.post("/browser/snapshot", json=OWNER)
    assert after.status_code == 200, after.json()
    assert "4000000000000002" not in after.text

    page = open_checkout(service, f"{pages}/checkout-split-frames.html")
    pay = ref_of(page, "Pay $20.00")
    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed", paid
    snapshot = str(paid["page"]["snapshot"])
    assert (
        "card ending 4242 (16 digits), expiring 04/31, for Priya Rao; security code matched"
        in snapshot
    )


def test_a_not_yet_loaded_cross_origin_card_frame_cannot_receive_payment(
    service: TestClient, pages: str
) -> None:
    opened = open_checkout(service, f"{pages}/checkout-pending-frame.html")
    pay = ref_of(opened, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid == {"outcome": "take_over", "detail": NO_FIELDS, "page": None, "picture": None}
    assert "Not paid" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


def test_a_checkout_without_card_fields_is_left_to_the_rep(service: TestClient, pages: str) -> None:
    page = open_checkout(service, f"{pages}/checkout-no-card.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid == {"outcome": "take_over", "detail": NO_FIELDS, "page": None, "picture": None}
    assert "Not paid" in service.post("/browser/snapshot", json=OWNER).json()["snapshot"]


def test_a_checkout_that_changed_since_it_was_recorded_is_left_to_the_rep(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")
    digest = recorded(service, pay)
    more = service.post("/browser/click", json={**OWNER, "ref": ref_of(page, "Add another ticket")})
    assert "Pay $40.00" in more.json()["snapshot"]

    paid = fill_and_pay(service, pay, digest)

    assert paid == {"outcome": "take_over", "detail": CHANGED, "page": None, "picture": None}
    after = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "Order confirmed" not in after


def test_a_checkout_that_left_its_site_gets_no_card_typed_or_paid(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")
    digest = recorded(service, pay)

    def first_look(url: str) -> str:
        return pages.replace("127.0.0.1", "localhost")

    monkeypatch.setattr(private_fill, "page_origin", first_look)

    paid = fill_and_pay(service, pay, digest)

    assert paid == {"outcome": "take_over", "detail": LEFT_SITE, "page": None, "picture": None}
    after = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "Order confirmed" not in after
    assert "4242" not in after


def test_a_checkout_whose_site_cant_be_read_gets_no_card_typed_or_paid(
    service: TestClient, pages: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")
    digest = recorded(service, pay)

    def unreadable(url: str) -> str:
        return ""

    monkeypatch.setattr(private_fill, "page_origin", unreadable)

    paid = fill_and_pay(service, pay, digest)

    assert paid == {"outcome": "take_over", "detail": UNCHECKED, "page": None, "picture": None}
    after = service.post("/browser/snapshot", json=OWNER).json()["snapshot"]
    assert "Order confirmed" not in after
    assert "4242" not in after


DECLINED = {**CARD, "number": "4000000000000002"}


def test_a_declined_card_answers_the_sites_words_and_leaves_no_card_on_the_page(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout.html")
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay), DECLINED)

    assert paid["outcome"] == "declined"
    assert paid["detail"] == "Your card was declined."
    assert "4000000000000002" not in str(paid)
    after = service.post("/browser/snapshot", json=OWNER)
    assert after.status_code == 200, after.json()


def test_a_country_list_is_chosen_and_a_two_digit_year_is_typed_short(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout-lists.html")
    pay = ref_of(page, "Pay $90.00")

    paid = fill_and_pay(service, pay, recorded(service, pay))

    assert paid["outcome"] == "confirmed", paid
    snapshot = str(paid["page"]["snapshot"])
    assert "Card ending 4242, expiring 04/31, billed in US." in snapshot


def test_a_declined_card_is_cleared_from_its_field_and_any_field_the_page_copied_it_into(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout-lists.html")
    pay = ref_of(page, "Pay $90.00")

    paid = fill_and_pay(service, pay, recorded(service, pay), DECLINED)

    assert paid["outcome"] == "declined", paid
    snapshot = str(service.post("/browser/snapshot", json=OWNER).json()["snapshot"])
    assert "Card 0 long, again 0 long, email dana@acme.com" in snapshot


def test_a_page_still_holding_a_privately_typed_code_comes_back_without_a_picture(
    service: TestClient, pages: str
) -> None:
    page = open_checkout(service, f"{pages}/checkout-code.html")
    code = {"id": "code", "kind": "otp", "target": {"selector": "#code"}, "value": "482913"}
    typed = service.post("/browser/fill-private", json={**OWNER, "origin": pages, "fields": [code]})
    assert typed.status_code == 200, typed.json()
    assert typed.json()["fields"][0]["status"] == "filled"
    pay = ref_of(page, "Pay $20.00")

    paid = fill_and_pay(service, pay, recorded(service, pay), DECLINED)

    assert paid["outcome"] == "declined"
    assert paid["page"] is not None
    assert "482913" not in str(paid["page"])
    assert paid["picture"] is None


def test_the_card_is_in_no_log_answer_evidence_or_file(
    pages: str, data_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    app = create_app(data_dir=data_dir, key_hash=hash_of(KEY), headless=True, give_up_after=20)
    with TestClient(app, headers={"Authorization": f"Bearer {KEY}"}) as service:
        answers = _pay_at_every_checkout(service, pages)
    logged = [
        f"{record.name} {record.getMessage()} {record.exc_text or ''}" for record in caplog.records
    ]
    files = [
        path.read_bytes().decode(errors="replace")
        for path in data_dir.rglob("*")
        if path.is_file() and "browser-profile" not in path.parts
    ]
    assert len(logged) > 10, "debug logging wasn't captured"
    for text in [*answers, *logged, *files]:
        for number in ("4242424242424242", "4000000000000002", "4242-not-a-card"):
            assert re.search("[ -]?".join(number), text) is None, text[:500]
        assert re.search(rf"(?<![\w#\[]){CVC}(?![\w\]])", text) is None, text[:500]


def _pay_at_every_checkout(service: TestClient, pages: str) -> list[str]:
    answers: list[str] = []
    for url, card in [
        ("checkout.html", CARD),
        ("checkout.html", DECLINED),
        ("checkout-frame.html", CARD),
        ("checkout-cross-origin.html", CARD),
        ("checkout-split-frames.html", CARD),
        ("checkout-split-frames.html", DECLINED),
        ("checkout-no-card.html", CARD),
    ]:
        page = open_checkout(service, f"{pages}/{url}")
        pay = ref_of(page, "Pay $20.00")
        evidence = service.post("/browser/evidence", json={**OWNER, "ref": pay})
        paid = service.post(
            "/browser/fill-and-pay",
            json={
                **OWNER,
                "ref": pay,
                "expected_evidence": evidence.json()["digest"],
                "card": card,
            },
        )
        after = [
            service.post(path, json=OWNER) for path in ("/browser/snapshot", "/browser/picture")
        ]
        answers += [str(page["snapshot"]), evidence.text, paid.text, *(each.text for each in after)]
    bad = dict(CARD, number="4242-not-a-card")
    refused = service.post("/browser/fill-and-pay", json={**OWNER, "ref": 1, "card": bad})
    assert refused.status_code == 422
    answers.append(refused.text)
    return answers
