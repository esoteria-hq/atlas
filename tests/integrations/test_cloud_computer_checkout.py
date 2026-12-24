"""Paying at a checkout on the cloud computer: the one-time card goes to the fill-and-pay route in
one request body and nowhere else; its text masks all but the last four digits."""

import copy
import json
import logging
import pickle

import pytest

from atlas.integrations.cloud_computer import Asker, Page
from atlas.integrations.cloud_computer_checkout import (
    HANDED_BACK_EXPLANATIONS,
    BillingAddress,
    CheckoutResult,
    HandedBackCause,
    OneTimeCard,
    classify_take_over_cause,
    handed_back_explanation,
    handed_back_message,
)
from tests.fakes.fake_cloud_computer import FakeCloudComputer

pytestmark = pytest.mark.anyio

NUMBER = "4242424242424242"
BUYER = Asker(session_id="buyer", trigger="chat", task_id="buy-saastr-ticket", epoch=3)


def one_time_card() -> OneTimeCard:
    return OneTimeCard(
        number=NUMBER,
        expiry_month=4,
        expiry_year=2031,
        cvc="7319",
        name="Priya Rao",
        billing_address=BillingAddress(
            line1="1 Market St",
            city="San Francisco",
            region="CA",
            postal_code="94105",
            country="US",
        ),
    )


def test_a_one_time_card_shows_only_its_last_four_digits() -> None:
    card = one_time_card()

    for text in (repr(card), str(card), f"{card}", f"{card!r}", f"{card:>40}".strip()):
        assert text == "OneTimeCard(ending 4242)"
    assert card.last4 == "4242"


def test_a_one_time_card_has_no_json_or_stored_form() -> None:
    card = one_time_card()

    with pytest.raises(TypeError):
        json.dumps(card)
    with pytest.raises(TypeError):
        pickle.dumps(card)
    with pytest.raises(TypeError):
        copy.deepcopy(card)
    assert not hasattr(card, "__dict__")


async def test_fill_and_pay_sends_the_card_once_and_answers_the_outcome(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake = FakeCloudComputer()
    fake.page("https://saastr.com/checkout", title="Order confirmed", snapshot="Thank you")
    await fake.client().navigate("https://saastr.com/checkout", BUYER)
    computer = fake.client()

    paid = await computer.fill_and_pay(one_time_card(), pay_button=21, evidence="d1", asker=BUYER)

    assert paid == CheckoutResult(
        outcome="confirmed",
        detail="Paid with the card ending 4242: the site confirmed the order.",
        page=Page("https://saastr.com/checkout", "Order confirmed", "Thank you"),
        picture="",
    )
    sent = [each for each in fake.requests if NUMBER in json.dumps(each.body)]
    assert [each.path for each in sent] == ["/browser/fill-and-pay"]
    assert sent[0].body == {
        "ref": 21,
        "expected_evidence": "d1",
        "card": {
            "number": NUMBER,
            "expiry_month": 4,
            "expiry_year": 2031,
            "cvc": "7319",
            "name": "Priya Rao",
            "billing_address": {
                "line1": "1 Market St",
                "line2": "",
                "city": "San Francisco",
                "region": "CA",
                "postal_code": "94105",
                "country": "US",
            },
        },
        "session_id": "buyer",
        "trigger": "chat",
        "task_id": "buy-saastr-ticket",
        "epoch": 3,
    }
    assert all(NUMBER not in record.getMessage() for record in caplog.records)


async def test_a_checkout_the_cloud_computer_cant_pay_answers_take_over() -> None:
    fake = FakeCloudComputer()
    fake.checkout = CheckoutResult(
        outcome="take_over", detail="Atlas couldn't find the card fields on this checkout."
    )

    paid = await fake.client().fill_and_pay(
        one_time_card(), pay_button=21, evidence="d1", asker=BUYER
    )

    assert paid == CheckoutResult(
        outcome="take_over", detail="Atlas couldn't find the card fields on this checkout."
    )
    assert paid.handed_back_cause == "card_details"


@pytest.mark.parametrize(
    ("cause", "expected_text"),
    [
        ("checkout_total", "couldn't confirm the total on the checkout page"),
        ("checkout_address", "couldn't confirm the shipping address on the checkout page"),
        ("checkout_item", "couldn't confirm the item's price on the checkout page"),
        ("store", "the checkout page wasn't this order's store"),
        ("card_details", "couldn't enter your saved card on the checkout page"),
        ("setting_changed", "couldn't confirm auto-approve still applies here"),
        ("other", "the checkout didn't go through on it"),
    ],
)
def test_handed_back_causes_map_to_exact_plain_explanations(
    cause: HandedBackCause, expected_text: str
) -> None:
    assert HANDED_BACK_EXPLANATIONS[cause] == expected_text
    assert handed_back_explanation(cause) == expected_text
    message = handed_back_message(cause)
    assert expected_text in message
    assert "—" not in message and "!" not in message


@pytest.mark.parametrize(
    ("detail", "expected_cause"),
    [
        ("The card fields are in a frame Atlas can't type into.", "card_details"),
        ("Atlas couldn't find the card fields on this checkout.", "card_details"),
        ("Checkout total changed on the page before paying.", "checkout_total"),
        ("Shipping address on checkout did not match.", "checkout_address"),
        ("Item price on checkout differed from approved unit price.", "checkout_item"),
        ("The page navigated to a different store domain.", "store"),
        ("Auto-approve setting changed before payment.", "setting_changed"),
        ("A modal blocked the checkout button.", "other"),
    ],
)
def test_classify_take_over_cause_maps_detail_to_structured_cause(
    detail: str, expected_cause: HandedBackCause
) -> None:
    assert classify_take_over_cause(detail) == expected_cause
    assert CheckoutResult("take_over", detail).handed_back_cause == expected_cause
    assert CheckoutResult("confirmed", detail).handed_back_cause is None
