"""Billing as the window reads it from the gateway: the Plan's price for Start your Atlas, the
Billing tab's card, next payment and invoices, and Stripe's customer portal opened at one step."""

from typing import get_args

import pytest
from fastapi.testclient import TestClient

from atlas.api.contracts.billing import BillingCancelReason, BillingRenewing, BillingView
from atlas.api.contracts.plan import PlanView
from atlas.gateway import billing
from tests.fakes.fake_billing_stripe import as_body, checkout_completed, signed
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_sign_in import sign_in

SAME_SITE = {"Origin": WEBSITE}


@pytest.fixture
def browser(server: Server) -> TestClient:
    """priya@acme.com, signed in at the website, with no Plan."""
    server.issuers.who = google("priya@acme.com")
    signed_in = server.website()
    sign_in(signed_in, server)
    return signed_in


def test_the_plan_carries_its_price_for_start_your_atlas(browser: TestClient) -> None:
    view = PlanView.model_validate(browser.get("/account/plan").json())

    assert (view.plan, view.price) == ("no-plan", "$259 a month")


def test_no_price_where_paying_isnt_set_up(server: Server, browser: TestClient) -> None:
    server.stripe.down = True

    assert browser.get("/account/plan").json()["price"] is None


def paid_through_checkout(server: Server, browser: TestClient) -> None:
    """priya's Plan paid through Checkout: sub_1 for cus_1, a Visa ending 4242, one invoice."""
    account = server.accounts().account_for_email("priya@acme.com")
    assert account is not None
    server.stripe.subscribe(account.id, until=server.wall[0] + 30 * 86_400)
    body = as_body(checkout_completed(account.id))
    sent = server.gateway().post(
        "/stripe/events",
        content=body,
        headers={
            "Stripe-Signature": signed(body, at=server.wall[0]),
            "Content-Type": "application/json",
        },
    )
    assert sent.status_code == 200
    server.stripe.card = {"brand": "visa", "last4": "4242"}
    server.stripe.invoices["cus_1"] = [
        {
            "created": 1792368000,
            "amount_paid": 25900,
            "currency": "usd",
            "status": "paid",
            "hosted_invoice_url": "https://invoice.stripe.com/i/in_1",
            "id": "in_1",
        }
    ]


def test_billing_shows_the_card_and_invoices_stripe_holds(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)

    view = BillingView.model_validate(browser.get("/account/billing").json())

    assert view.card is not None
    assert (view.card.brand, view.card.last4) == ("visa", "4242")
    assert [(i.at, i.amount, i.paid, i.url) for i in view.invoices] == [
        (1792368000, "$259.00", True, "https://invoice.stripe.com/i/in_1")
    ]


def test_a_free_plan_has_nothing_at_stripe_to_show(server: Server) -> None:
    server.user("alice", "priya@acme.com")
    server.issuers.who = google("priya@acme.com")
    browser = server.website()
    sign_in(browser, server)

    view = BillingView.model_validate(browser.get("/account/billing").json())

    assert (view.card, view.invoices, view.can_manage) == (None, [], False)
    assert server.stripe.reads == 0


@pytest.mark.parametrize(
    ("to", "flow"),
    [
        (
            "card",
            {
                "flow_data[type]": "payment_method_update",
                "flow_data[after_completion][type]": "redirect",
                "flow_data[after_completion][redirect][return_url]": f"{WEBSITE}/#billing",
            },
        ),
        (
            "cancel",
            {
                "flow_data[type]": "subscription_cancel",
                "flow_data[subscription_cancel][subscription]": "sub_1",
                "flow_data[after_completion][type]": "redirect",
                "flow_data[after_completion][redirect][return_url]": f"{WEBSITE}/#billing",
            },
        ),
        ("invoices", {}),
    ],
)
def test_stripe_opens_at_the_step_asked_and_comes_back_to_billing(
    server: Server, browser: TestClient, to: str, flow: dict[str, str]
) -> None:
    paid_through_checkout(server, browser)

    opened = browser.post("/account/billing/stripe", json={"to": to}, headers=SAME_SITE)

    assert opened.json() == {"url": "https://billing.stripe.com/p/session/bps_1"}
    assert server.stripe.portals == [
        {"customer": "cus_1", "return_url": f"{WEBSITE}/#billing", **flow}
    ]


def test_stripe_isnt_opened_for_an_account_with_no_customer(browser: TestClient) -> None:
    opened = browser.post("/account/billing/stripe", json={"to": "card"}, headers=SAME_SITE)

    assert opened.status_code == 409


def test_a_card_set_on_the_customer_shows_when_the_subscription_has_none(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)
    server.stripe.card = None
    server.stripe.customer_card = {"brand": "mastercard", "last4": "5454"}

    view = BillingView.model_validate(browser.get("/account/billing").json())

    assert view.card is not None
    assert (view.card.brand, view.card.last4) == ("mastercard", "5454")


def test_a_free_plan_given_after_paying_has_nothing_at_stripe(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)
    accounts = server.accounts()
    account = accounts.account_for_email("priya@acme.com")
    assert account is not None
    accounts.plans.give_free(account.id, None)

    view = BillingView.model_validate(browser.get("/account/billing").json())
    opened = browser.post("/account/billing/stripe", json={"to": "card"}, headers=SAME_SITE)

    assert (view.card, view.can_manage, opened.status_code) == (None, False, 409)


def test_a_stripe_that_cant_be_read_is_asked_again_only_after_a_while(
    server: Server, browser: TestClient
) -> None:
    server.stripe.down = True

    first = PlanView.model_validate(browser.get("/account/plan").json())
    browser.get("/account/plan")

    assert server.stripe.price_reads == 1
    # Paying is set up here; only the price couldn't be read, so Continue to payment still shows.
    assert (first.price, first.can_pay) == (None, True)


def test_billing_lists_paid_and_open_invoices_only(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)
    made = {"amount_paid": 0, "amount_due": 25900, "currency": "usd"}
    server.stripe.invoices["cus_1"] = [
        {"id": "in_draft", "created": 1792400000, "status": "draft", **made},
        {"id": "in_open", "created": 1792390000, "status": "open", **made},
        {"id": "in_void", "created": 1792380000, "status": "void", **made},
        {"id": "in_paid", "created": 1792370000, "status": "paid", **made, "amount_paid": 25900},
    ]

    view = BillingView.model_validate(browser.get("/account/billing").json())

    assert [(i.id, i.paid) for i in view.invoices] == [("in_open", False), ("in_paid", True)]


def test_renew_opens_stripes_portal_home(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)

    browser.post("/account/billing/stripe", json={"to": "renew"}, headers=SAME_SITE)

    assert server.stripe.portals == [{"customer": "cus_1", "return_url": f"{WEBSITE}/#billing"}]


def test_an_ask_too_big_to_be_one_is_refused_before_it_is_all_read(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)

    refused = browser.post(
        "/account/billing/stripe",
        content=b'{"to": "card", "pad": "' + b"x" * 1_000_000 + b'"}',
        headers={**SAME_SITE, "Content-Type": "application/json"},
    )

    assert refused.status_code == 413
    assert server.stripe.portals == []


def test_cancelling_keeps_atlas_until_the_paid_month_ends(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)
    until = browser.get("/account/plan").json()["until"]

    cancelled = browser.post(
        "/account/billing/cancel", json={"reason": "too_expensive"}, headers=SAME_SITE
    )

    assert BillingRenewing.model_validate(cancelled.json()) == BillingRenewing(
        renews=False, until=until
    )
    view = PlanView.model_validate(browser.get("/account/plan").json())
    assert (view.renews, view.until) == (False, until)
    sent = server.stripe.updates["sub_1"]
    assert sent == {
        "cancel_at_period_end": "true",
        "cancellation_details[feedback]": "too_expensive",
    }


def test_keep_my_plan_undoes_a_cancel(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)
    browser.post("/account/billing/cancel", json={}, headers=SAME_SITE)

    kept = browser.post("/account/billing/keep", headers=SAME_SITE)

    assert kept.status_code == 200
    assert browser.get("/account/plan").json()["renews"] is True
    assert server.stripe.updates["sub_1"] == {"cancel_at_period_end": "false"}


def test_a_plan_not_paid_through_stripe_cant_be_cancelled_here(browser: TestClient) -> None:
    refused = browser.post("/account/billing/cancel", json={}, headers=SAME_SITE)

    assert refused.status_code == 409


def test_a_reason_stripe_doesnt_know_is_refused(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)

    refused = browser.post("/account/billing/cancel", json={"reason": "meh"}, headers=SAME_SITE)

    assert refused.status_code == 400
    assert server.stripe.updates == {}


def test_a_cancel_stripe_refuses_leaves_the_plan_renewing(
    server: Server, browser: TestClient
) -> None:
    paid_through_checkout(server, browser)
    server.stripe.down = True

    refused = browser.post("/account/billing/cancel", json={}, headers=SAME_SITE)

    server.stripe.down = False
    assert refused.status_code == 502
    assert browser.get("/account/plan").json()["renews"] is True


def test_the_gateway_takes_the_reasons_the_window_offers() -> None:
    assert set(get_args(BillingCancelReason.__value__)) == billing.REASONS


def test_billing_lists_a_years_invoices(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)
    paid = server.stripe.invoices["cus_1"][0]
    server.stripe.invoices["cus_1"] = [
        {**paid, "id": f"in_{n}", "created": paid["created"] - n * 2_592_000} for n in range(15)
    ]

    view = BillingView.model_validate(browser.get("/account/billing").json())

    assert [i.id for i in view.invoices] == [f"in_{n}" for n in range(12)]


def test_the_plan_says_since_when_it_has_been_paid(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)

    view = PlanView.model_validate(browser.get("/account/plan").json())

    assert view.since == server.wall[0]


def test_a_reason_that_isnt_a_word_is_refused(server: Server, browser: TestClient) -> None:
    paid_through_checkout(server, browser)

    refused = browser.post("/account/billing/cancel", json={"reason": [1]}, headers=SAME_SITE)

    assert refused.status_code == 400
