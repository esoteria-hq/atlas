"""Esoteria's Stripe calls the gateway and the builder make, against a fake Stripe."""

import httpx
import pytest

from atlas.gateway.plans import Plan
from atlas.gateway.stripe import Payments, Price, StripeError, verified_event
from tests.fakes.fake_billing_stripe import SECRET_KEY, WEBHOOK_SECRET, FakeBillingStripe, signed

NOW = 1_800_000_000.0
PLAN = Plan("acc_1", "paid", "active", NOW, None, "cus_1", "sub_1", NOW, True, "atlas-key")


def test_a_failed_build_is_refunded_its_latest_payment_and_cancelled_now() -> None:
    stripe = FakeBillingStripe()
    stripe.subscribe("acc_1", subscription="sub_1", customer="cus_1")
    stripe.payments["cus_1"].insert(0, {"id": "pi_failed", "status": "requires_payment_method"})

    Payments(SECRET_KEY, httpx.MockTransport(stripe.handle)).refund(PLAN)

    assert stripe.cancelled == ["sub_1"]
    assert stripe.refunded == ["pi_1"]


def test_a_refund_with_nothing_paid_is_said() -> None:
    stripe = FakeBillingStripe()
    stripe.subscribe("acc_1")
    stripe.payments["cus_1"].clear()

    with pytest.raises(StripeError, match="no payment"):
        Payments(SECRET_KEY, httpx.MockTransport(stripe.handle)).refund(PLAN)


def test_a_signed_event_is_read_and_a_tampered_one_isnt() -> None:
    body = b'{"id": "evt_1", "type": "invoice.paid"}'
    header = signed(body, at=NOW)

    assert verified_event(body, header, WEBHOOK_SECRET, NOW) == {
        "id": "evt_1",
        "type": "invoice.paid",
    }
    assert verified_event(body + b" ", header, WEBHOOK_SECRET, NOW) is None
    assert verified_event(body, header, WEBHOOK_SECRET, NOW + 301) is None
    assert verified_event(body, "t=abc,v1=00", WEBHOOK_SECRET, NOW) is None


@pytest.mark.parametrize(
    ("price", "shown"),
    [
        (Price(25900, "usd", "month"), "$259 a month"),
        (Price(25950, "usd", "month"), "$259.50 a month"),
        (Price(120000, "eur", "year"), "EUR 1,200 a year"),
    ],
)
def test_the_price_reads_as_a_person_says_it(price: Price, shown: str) -> None:
    assert price.shown() == shown


def test_a_plan_whose_grace_ran_out_is_cancelled_with_nothing_refunded() -> None:
    stripe = FakeBillingStripe()
    stripe.subscribe("acc_1")

    Payments(SECRET_KEY, httpx.MockTransport(stripe.handle)).cancel(PLAN)

    assert (stripe.cancelled, stripe.refunded) == (["sub_1"], [])
