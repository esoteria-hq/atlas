"""Changing the card on Atlas's own page: the gateway makes a SetupIntent for Stripe's card box
and, once Stripe has the new card, makes it the Plan's, paying an invoice still owed."""

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.billing import BillingCardSaved, BillingCardStarted, BillingView
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_billing import paid_through_checkout
from tests.gateway.test_sign_in import sign_in

SAME_SITE = {"Origin": WEBSITE}
CARD_KEY = "pk_test_atlas"


@pytest.fixture
def browser(server: Server) -> TestClient:
    """priya@acme.com, signed in at the website, her Plan paid through Stripe, the box on."""
    server.publishable_key = CARD_KEY
    server.issuers.who = google("priya@acme.com")
    signed_in = server.website()
    sign_in(signed_in, server)
    paid_through_checkout(server, signed_in)
    return signed_in


def test_billing_says_the_card_box_is_on(browser: TestClient) -> None:
    assert BillingView.model_validate(browser.get("/account/billing").json()).card_box is True


def test_the_box_starts_with_a_setup_for_the_customer(server: Server, browser: TestClient) -> None:
    started = browser.post("/account/billing/card/start", headers=SAME_SITE)

    assert BillingCardStarted.model_validate(started.json()) == BillingCardStarted(
        client_secret="seti_1_secret_x", publishable_key=CARD_KEY
    )
    assert server.stripe.setups["seti_1"]["customer"] == "cus_1"


def test_a_card_stripe_set_up_becomes_the_plans(server: Server, browser: TestClient) -> None:
    browser.post("/account/billing/card/start", headers=SAME_SITE)
    server.stripe.finish_setup("seti_1", {"brand": "mastercard", "last4": "4444"})

    saved = browser.post(
        "/account/billing/card", json={"setup_intent": "seti_1"}, headers=SAME_SITE
    )

    assert BillingCardSaved.model_validate(saved.json()).card.last4 == "4444"
    assert server.stripe.customer_defaults["cus_1"] == "pm_seti_1"
    assert server.stripe.updates["sub_1"] == {"default_payment_method": "pm_seti_1"}


def test_another_customers_setup_is_refused(server: Server, browser: TestClient) -> None:
    server.stripe.setups["seti_9"] = {"id": "seti_9", "customer": "cus_9", "status": "succeeded"}

    refused = browser.post(
        "/account/billing/card", json={"setup_intent": "seti_9"}, headers=SAME_SITE
    )

    assert refused.status_code == 403
    assert server.stripe.customer_defaults == {}


def test_a_new_card_pays_the_invoice_still_owed(server: Server, browser: TestClient) -> None:
    server.stripe.invoices["cus_1"].insert(
        0,
        {
            "id": "in_due",
            "created": 1794960000,
            "amount_due": 25900,
            "currency": "usd",
            "status": "open",
            "hosted_invoice_url": None,
        },
    )
    browser.post("/account/billing/card/start", headers=SAME_SITE)
    server.stripe.finish_setup("seti_1", {"brand": "visa", "last4": "1881"})

    browser.post("/account/billing/card", json={"setup_intent": "seti_1"}, headers=SAME_SITE)

    assert server.stripe.paid_invoices == ["in_due"]


def test_with_no_publishable_key_the_box_is_off(server: Server, browser: TestClient) -> None:
    server.publishable_key = None

    started = browser.post("/account/billing/card/start", headers=SAME_SITE)

    assert started.status_code == 409
    assert BillingView.model_validate(browser.get("/account/billing").json()).card_box is False


def test_saving_needs_a_setup_and_starting_takes_none(server: Server, browser: TestClient) -> None:
    saved = browser.post("/account/billing/card", json={}, headers=SAME_SITE)
    started = browser.post(
        "/account/billing/card/start", json={"setup_intent": "seti_1"}, headers=SAME_SITE
    )

    assert (saved.status_code, started.status_code) == (400, 400)
    assert server.stripe.setups == {}


def test_a_setup_id_that_isnt_one_never_reaches_stripe(server: Server, browser: TestClient) -> None:
    refused = browser.post(
        "/account/billing/card", json={"setup_intent": "../customers/cus_9"}, headers=SAME_SITE
    )

    assert refused.status_code == 400


def test_a_card_saved_stays_saved_when_the_invoice_owed_is_declined(
    server: Server, browser: TestClient
) -> None:
    server.stripe.invoices["cus_1"].insert(
        0,
        {
            "id": "in_declined",
            "created": 1794960000,
            "amount_due": 25900,
            "currency": "usd",
            "status": "open",
            "hosted_invoice_url": None,
        },
    )
    browser.post("/account/billing/card/start", headers=SAME_SITE)
    server.stripe.finish_setup("seti_1", {"brand": "visa", "last4": "1881"})

    saved = browser.post(
        "/account/billing/card", json={"setup_intent": "seti_1"}, headers=SAME_SITE
    )

    assert saved.status_code == 200
    assert server.stripe.customer_defaults["cus_1"] == "pm_seti_1"
