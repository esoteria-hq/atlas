"""Paying for a Plan as a signed-in browser and Stripe do it: Start your Atlas, Checkout, Stripe's
signed events, the Plan's page sending billing to Atlas, and what the gateway lets through after
each; an invited guest paying during their Free week, as they do once its Model allowance is used
up, the paid Plan taking the Free week's place."""

import re
from datetime import UTC, datetime

import httpx2 as httpx
import pytest
from fastapi.testclient import TestClient

from atlas.gateway.plans import PAYMENT_GRACE, RENEWING
from tests.fakes.fake_billing_stripe import (
    PRICE,
    as_body,
    checkout_completed,
    event,
    invoice_failed,
    signed,
)
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server
from tests.gateway.test_sign_in import sign_in

DAY = 86_400.0
SAME_SITE = {"Origin": WEBSITE}


@pytest.fixture
def browser(server: Server) -> TestClient:
    """priya@acme.com, signed in at the website, with no Plan."""
    server.issuers.who = google("priya@acme.com")
    signed_in = server.website()
    sign_in(signed_in, server)
    return signed_in


def _account(server: Server) -> str:
    account = server.accounts().account_for_email("priya@acme.com")
    assert account is not None
    return account.id


def _send(server: Server, sent: dict[str, object], *, at: float | None = None) -> httpx.Response:
    body = as_body(sent)
    stamp = server.wall[0] if at is None else at
    return server.gateway().post(
        "/stripe/events",
        content=body,
        headers={"Stripe-Signature": signed(body, at=stamp), "Content-Type": "application/json"},
    )


def _paid(server: Server) -> str:
    account = _account(server)
    server.stripe.subscribe(account, until=server.wall[0] + 30 * DAY)
    assert _send(server, checkout_completed(account)).status_code == 200
    return account


def _built(server: Server, account: str) -> None:
    """The builder made the Account's Atlas: alice's profile."""
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.give_profile(account, "alice")


def test_start_your_plan_shows_the_price_from_stripe(browser: TestClient) -> None:
    page = browser.get("/plan")

    assert page.status_code == 200
    assert "Start your Atlas" in page.text
    assert "$259 a month" in page.text
    assert "Signed in as priya@acme.com" in page.text


def test_starting_opens_stripe_checkout_for_the_account(
    server: Server, browser: TestClient
) -> None:
    started = browser.post("/plan/start", headers=SAME_SITE)

    assert (started.status_code, started.headers["location"]) == (
        303,
        "https://checkout.stripe.com/c/pay/cs_1",
    )
    [made] = server.stripe.checkouts
    assert made["mode"] == "subscription"
    assert made["line_items[0][price]"] == PRICE
    assert made["customer_email"] == "priya@acme.com"
    assert (
        made["client_reference_id"]
        == made["subscription_data[metadata][account]"]
        == _account(server)
    )
    assert made["automatic_tax[enabled]"] == "true"
    assert made["success_url"] == f"{WEBSITE}/plan?paid=1"


def test_starting_from_another_site_is_refused(server: Server, browser: TestClient) -> None:
    refused = browser.post("/plan/start", headers={"Origin": "https://evil.example"})

    assert refused.status_code == 403
    assert server.stripe.checkouts == []


def test_a_browser_not_signed_in_signs_in_first(server: Server) -> None:
    sent = server.website().get("/plan")

    assert (sent.status_code, sent.headers["location"]) == (303, "/sign-in?next=/plan")


def test_a_completed_checkout_queues_the_build_and_shows_setting_up(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)

    accounts = server.accounts()
    plan = accounts.plans.of(account)
    assert plan is not None and (plan.kind, plan.status, plan.customer) == (
        "paid",
        "active",
        "cus_1",
    )
    assert accounts.jobs.pending(account, "build") is not None
    assert browser.get("/whoami").json()["plan"] == "setting-up"
    page = browser.get("/plan")
    assert "<h1>Setting up your Atlas</h1>" in page.text and page.headers["refresh"] == "3"
    assert "<li class='done'>Payment received</li>" in page.text
    assert "<li class='now'>Setting up your private Atlas</li>" in page.text


def test_coming_back_before_stripes_event_waits_on_the_same_page(browser: TestClient) -> None:
    page = browser.get("/plan", params={"paid": "1"})

    assert "<h1>Setting up your Atlas</h1>" in page.text
    assert "<li class='now'>Confirming your payment</li>" in page.text


def test_once_ready_the_website_goes_straight_into_atlas(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)

    back = browser.get("/plan", params={"paid": "1"})
    later = browser.get("/plan")

    assert (back.status_code, back.headers["location"]) == (303, "/")
    assert "<h1>Your plan</h1>" in later.text and "Delete my account" in later.text


def test_paying_from_the_app_ends_by_sending_the_rep_back_to_it(
    server: Server, browser: TestClient
) -> None:
    page = browser.get("/plan", params={"from": "app"})
    started = browser.post("/plan/start", data={"from": "app"}, headers=SAME_SITE)
    _paid(server)
    back = browser.get("/plan", params={"from": "app", "paid": "1"})

    assert "<input type='hidden' name='from' value='app'>" in page.text
    assert started.status_code == 303
    assert server.stripe.checkouts[0]["success_url"] == f"{WEBSITE}/plan?from=app&paid=1"
    assert "<h1>Payment received</h1>" in back.text and "Atlas app" in back.text
    assert "all set" not in back.text.lower()
    assert "refresh" not in back.headers


def test_the_pay_page_asks_not_to_delete_but_who_is_paying(browser: TestClient) -> None:
    page = browser.get("/plan")

    assert "<h1>Start your Atlas</h1>" in page.text
    assert "Delete my account" not in page.text
    assert "action='/sign-out'>" in page.text and "Not you?" in page.text


def test_an_event_stripe_didnt_sign_changes_nothing(server: Server) -> None:
    server.accounts().make_account("sam@acme.com")
    body = as_body(checkout_completed("acc_x"))

    forged = server.gateway().post(
        "/stripe/events",
        content=body,
        headers={"Stripe-Signature": signed(body, secret="whsec_wrong", at=server.wall[0])},
    )
    stale = _send(server, checkout_completed("acc_x"), at=server.wall[0] - 600)

    assert (forged.status_code, stale.status_code) == (400, 400)
    assert server.stripe.reads == 0


def test_an_event_sent_twice_is_handled_once(server: Server, browser: TestClient) -> None:
    account = _paid(server)

    again = _send(server, checkout_completed(account))

    assert again.status_code == 200
    assert server.stripe.reads == 1


def test_events_out_of_order_leave_the_plan_as_stripe_has_it_now(
    server: Server, browser: TestClient
) -> None:
    account = _account(server)
    server.stripe.subscribe(account, status="past_due", until=server.wall[0] + 30 * DAY)

    _send(server, invoice_failed(event_id="evt_2"))
    _send(server, checkout_completed(account, event_id="evt_1"))

    plan = server.accounts().plans.of(account)
    assert plan is not None and plan.status == "past_due"
    assert plan.payment_failed_at == server.wall[0]


def test_a_renewal_that_fails_works_three_days_then_locks(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)
    server.stripe.subscriptions["sub_1"]["status"] = "past_due"
    _send(server, invoice_failed(event_id="evt_2"))
    failed = server.wall[0]

    server.wall[0] = failed + PAYMENT_GRACE - 60
    _send(server, invoice_failed(event_id="evt_3"))  # Stripe's next retry fails too
    works = browser.get("/whoami")
    banner = browser.get("/plan")
    works_until = browser.get("/account/plan").json()["works_until"]
    server.wall[0] = failed + PAYMENT_GRACE + 60
    ended = browser.get("/whoami")

    assert works.status_code == 200
    assert works_until == failed + PAYMENT_GRACE
    assert "Your last payment didn't go through" in banner.text
    assert (ended.status_code, ended.json()["plan"]) == (402, "locked")


def test_a_cancelled_plan_works_until_its_paid_date(server: Server, browser: TestClient) -> None:
    account = _paid(server)
    _built(server, account)
    paid_until = server.wall[0] + 30 * DAY

    server.wall[0] = paid_until - DAY
    works = browser.get("/whoami")
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"
    server.wall[0] = paid_until + 1
    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_9"
        ),
    )
    ended = browser.get("/whoami")
    page = browser.get("/plan")

    assert works.status_code == 200
    assert (ended.status_code, ended.json()["plan"]) == (402, "locked")
    assert "Your plan ended on" in page.text and "Restart your plan: $259 a month" in page.text


def test_a_plan_stripe_hasnt_renewed_yet_holds_a_day_past_its_end(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)

    server.wall[0] += 15 * DAY
    browser.get("/whoami")  # used now and then, so the browser stays signed in
    server.wall[0] += 15 * DAY + RENEWING - 60

    assert browser.get("/whoami").status_code == 200


def test_restarting_pays_with_the_same_stripe_customer(server: Server, browser: TestClient) -> None:
    _paid(server)
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"
    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_9"
        ),
    )

    browser.post("/plan/start", headers=SAME_SITE)

    made = server.stripe.checkouts[-1]
    assert (made["customer"], made.get("customer_email")) == ("cus_1", None)


def test_a_full_server_offers_no_checkout_and_says_theyll_be_emailed(
    server: Server, browser: TestClient
) -> None:
    server.most_reps = 0

    page = browser.get("/plan")
    started = browser.post("/plan/start", headers=SAME_SITE)

    assert "Atlas is at capacity" in page.text and "nothing has been charged" in page.text
    assert (started.status_code, started.headers["location"]) == (303, "/plan")
    assert server.stripe.checkouts == []
    assert server.accounts().jobs.waiting() == [_account(server)]
    assert browser.get("/whoami").json()["plan"] == "full"


def test_the_plan_page_sends_billing_to_atlas_not_stripe(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)

    page = browser.get("/plan")
    old_tab = browser.post("/plan/manage", headers=SAME_SITE)

    assert "Paid. It renews on" in page.text
    assert "Manage your plan" not in page.text
    assert "href='/#billing'" in page.text and "Settings › Billing" in page.text
    assert (old_tab.status_code, old_tab.headers["location"]) == (303, "/#billing")
    assert server.stripe.portals == []


def test_stripe_down_is_said_and_the_event_kept_for_stripe_to_send_again(
    server: Server, browser: TestClient
) -> None:
    account = _account(server)
    server.stripe.subscribe(account)
    server.stripe.down = True

    sent = _send(server, checkout_completed(account))
    started = browser.post("/plan/start", headers=SAME_SITE)
    server.stripe.down = False
    again = _send(server, checkout_completed(account))

    assert (sent.status_code, started.status_code, again.status_code) == (503, 502, 200)
    assert server.accounts().plans.of(account) is not None


def test_deleting_the_account_needs_its_email_typed(server: Server, browser: TestClient) -> None:
    _paid(server)

    wrong = browser.post("/plan/delete", data={"email": "someone@else.com"}, headers=SAME_SITE)

    assert wrong.status_code == 400
    assert server.stripe.cancelled == []
    assert browser.get("/plan").status_code == 200


def test_back_from_a_wrong_email_reaches_the_delete_form_again(browser: TestClient) -> None:
    wrong = browser.post("/plan/delete", data={"email": "someone@else.com"}, headers=SAME_SITE)

    assert wrong.status_code == 400
    assert "href='/plan?delete=1'>Back</a>" in wrong.text
    assert "action='/plan/delete'" in browser.get("/plan", params={"delete": "1"}).text


def test_deleting_the_account_cancels_its_plan_signs_out_everywhere_and_queues_it_gone(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)
    _, desktop = server.accounts().add_device(account, "desktop", "Priya's MacBook")

    deleted = browser.post("/plan/delete", data={"email": "Priya@Acme.com"}, headers=SAME_SITE)

    assert deleted.status_code == 200 and "being deleted" in deleted.text
    assert server.stripe.cancelled == ["sub_1"]
    assert server.stripe.refunded == []
    assert (
        server.gateway().get("/whoami", headers={"Authorization": f"Bearer {desktop}"}).status_code
        == 401
    )
    assert server.accounts().jobs.pending(account, "forget") is not None


def test_an_old_subscriptions_event_never_undoes_a_newer_plan(
    server: Server, browser: TestClient
) -> None:
    account = _account(server)
    old = server.stripe.subscribe(account, subscription="sub_old", status="past_due")
    server.stripe.subscribe(account, subscription="sub_new", until=server.wall[0] + 30 * DAY)
    _send(server, checkout_completed(account, subscription="sub_new"))

    _send(server, invoice_failed(subscription="sub_old", event_id="evt_2"))
    old["status"] = "canceled"
    _send(server, event("customer.subscription.deleted", old, event_id="evt_3"))

    plan = server.accounts().plans.of(account)
    assert plan is not None and (plan.subscription, plan.status) == ("sub_new", "active")


def test_a_refunded_plan_stays_refunded_when_stripe_says_its_cancelled(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    server.accounts().plans.mark_refunded(account)
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"

    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_9"
        ),
    )

    assert "refunded your payment in full" in browser.get("/plan").text


def test_a_payment_that_completes_after_the_server_filled_is_built_not_kept_waiting(
    server: Server, browser: TestClient
) -> None:
    server.most_reps = 0

    account = _paid(server)

    accounts = server.accounts()
    assert accounts.jobs.pending(account, "build") is not None
    assert accounts.jobs.waiting() == []
    assert browser.get("/whoami").json()["plan"] == "setting-up"


def test_a_cancelled_plan_says_it_wont_renew(server: Server, browser: TestClient) -> None:
    account = _paid(server)
    _built(server, account)
    server.stripe.subscriptions["sub_1"]["cancel_at_period_end"] = True

    _send(
        server,
        event(
            "customer.subscription.updated", server.stripe.subscriptions["sub_1"], event_id="evt_4"
        ),
    )

    page = browser.get("/plan").text
    assert "It's cancelled, so it won't renew." in page and "renews on" not in page


def test_a_locked_rep_restarts_even_on_a_full_server(server: Server, browser: TestClient) -> None:
    account = _paid(server)
    _built(server, account)
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"
    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_9"
        ),
    )
    server.most_reps = 0

    started = browser.post("/plan/start", headers=SAME_SITE)

    assert started.headers["location"].startswith("https://checkout.stripe.com/")


def test_paying_from_the_app_keeps_saying_so_through_signing_in(server: Server) -> None:
    sent = server.website().get("/plan", params={"from": "app"})

    assert sent.headers["location"] == "/sign-in?next=%2Fplan%3Ffrom%3Dapp"


def test_waiting_after_paying_from_the_app_points_back_to_the_app(browser: TestClient) -> None:
    page = browser.get("/plan", params={"from": "app", "paid": "1"})

    assert "<li class='now'>Confirming your payment</li>" in page.text
    assert "the Atlas app" in page.text and "opens by itself when" not in page.text


def test_signed_in_from_the_app_with_a_plan_already_goes_back_to_it(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)

    page = browser.get("/plan", params={"from": "app"})

    assert "<h1>You're signed in</h1>" in page.text and "Atlas app" in page.text


def test_the_pay_page_says_what_you_get_and_who_in_one_line(browser: TestClient) -> None:
    page = browser.get("/plan")

    for line in (
        "Your own private Atlas, working through your mail, calendar and apps",
        "In your browser and the Mac app",
        "Nothing goes out unless you ask or your rules allow it",
    ):
        assert line in page.text
    assert "<div class='small'>Signed in as priya@acme.com · <form" in page.text


def test_settings_delete_my_account_still_reaches_the_form_with_no_plan(
    browser: TestClient,
) -> None:
    page = browser.get("/plan", params={"delete": "1"})

    assert "Delete my account" in page.text and "action='/plan/delete'" in page.text


def test_on_a_full_server_delete_my_account_reaches_its_form_and_joins_no_waiting_list(
    server: Server, browser: TestClient
) -> None:
    server.most_reps = 0

    page = browser.get("/plan", params={"delete": "1"})

    assert "action='/plan/delete'" in page.text
    assert "This deletes your account for good." in page.text
    assert "cancels your plan" not in page.text
    assert server.accounts().jobs.waiting() == []


def test_on_the_waiting_list_the_capacity_page_offers_delete_my_account(
    server: Server, browser: TestClient
) -> None:
    server.most_reps = 0
    browser.get("/plan")

    page = browser.get("/plan", params={"delete": "1"})
    deleted = browser.post("/plan/delete", data={"email": "Priya@Acme.com"}, headers=SAME_SITE)

    assert "Atlas is at capacity" in page.text and "action='/plan/delete'" in page.text
    assert "This deletes your account for good." in page.text
    assert deleted.status_code == 200 and "being deleted" in deleted.text
    assert "Your plan is cancelled" not in deleted.text
    assert server.accounts().jobs.pending(_account(server), "forget") is not None


def test_starting_with_a_good_plan_goes_to_it_and_opens_no_checkout(
    server: Server, browser: TestClient
) -> None:
    _paid(server)

    website = browser.post("/plan/start", headers=SAME_SITE)
    app = browser.post("/plan/start", data={"from": "app"}, headers=SAME_SITE)

    assert (website.status_code, website.headers["location"]) == (303, "/plan")
    assert (app.status_code, app.headers["location"]) == (303, "/plan?from=app")
    assert server.stripe.checkouts == []


def test_a_second_paid_subscription_is_cancelled_and_the_plan_kept(
    server: Server, browser: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    account = _paid(server)
    second = server.stripe.subscribe(
        account, subscription="sub_2", customer="cus_2", until=server.wall[0] + 30 * DAY
    )

    paid_twice = _send(server, checkout_completed(account, subscription="sub_2", event_id="evt_2"))
    replayed = _send(server, checkout_completed(account, subscription="sub_2", event_id="evt_2"))
    _send(server, event("customer.subscription.deleted", second, event_id="evt_3"))

    assert (paid_twice.status_code, replayed.status_code) == (200, 200)
    assert server.stripe.cancelled == ["sub_2"]
    plan = server.accounts().plans.of(account)
    assert plan is not None
    assert (plan.subscription, plan.customer, plan.status) == ("sub_1", "cus_1", "active")
    assert any(
        record.levelname == "WARNING" and "sub_2" in record.getMessage()
        for record in caplog.records
    )
    # Esoteria is told once, in the Accounts channel, so someone refunds it in Stripe.
    [told] = server.slack
    assert "sub_2" in told and "cus_2" in told and "refund" in told


def test_the_plan_pages_day_is_the_moment_for_the_browser_to_print_on_its_own_clock(
    server: Server, browser: TestClient
) -> None:
    account = _paid(server)
    _built(server, account)

    page = browser.get("/plan").text

    # The renewal is a moment, printed as its UTC day until the browser prints its own.
    [(moment, shown)] = re.findall(
        r"renews on <time datetime='([^']+)' data-day>([^<]+)</time>", page
    )
    at = datetime.fromisoformat(moment)
    assert at.tzinfo == UTC
    assert shown == f"{at.day} {at:%B %Y}"
    assert "toLocaleDateString" in page and "time[data-day]" in page


def on_free_week(server: Server) -> str:
    """priya@acme.com joined rowan@example.com's invite link, started her Free week, and her Atlas
    is built."""
    accounts = server.accounts()
    rowan = accounts.make_account("rowan@example.com")
    priya = _account(server)
    assert accounts.invites.join(accounts.invites.of(rowan.id).code, priya) == "joined"
    assert accounts.invites.start(priya, most_users=6)
    _built(server, priya)
    return priya


def test_a_guest_on_their_free_week_is_offered_a_plan_and_checkout_opens(
    server: Server, browser: TestClient
) -> None:
    on_free_week(server)

    page = browser.get("/plan")
    started = browser.post("/plan/start", headers=SAME_SITE)

    assert "Free until" in page.text
    assert "Start your plan" in page.text and "$259 a month" in page.text
    assert (started.status_code, started.headers["location"]) == (
        303,
        "https://checkout.stripe.com/c/pay/cs_1",
    )


def test_their_payment_replaces_the_free_week_and_is_never_cancelled(
    server: Server, browser: TestClient
) -> None:
    priya = on_free_week(server)
    server.stripe.subscribe(priya, until=server.wall[0] + 30 * DAY)

    assert _send(server, checkout_completed(priya)).status_code == 200

    plan = server.accounts().plans.of(priya)
    assert plan is not None and (plan.kind, plan.status, plan.subscription) == (
        "paid",
        "active",
        "sub_1",
    )
    assert server.stripe.cancelled == []
    assert server.slack == []
    assert "Paid. It renews on" in browser.get("/plan").text


def test_a_free_plan_esoteria_gave_by_hand_offers_no_plan(
    server: Server, browser: TestClient
) -> None:
    server.accounts().plans.give_free(_account(server), None)
    _built(server, _account(server))

    page = browser.get("/plan")

    assert "Free, from Esoteria." in page.text
    assert "Start your plan" not in page.text


def test_a_guest_paying_from_the_app_is_offered_a_plan_and_sent_back_to_the_app(
    server: Server, browser: TestClient
) -> None:
    priya = on_free_week(server)

    page = browser.get("/plan", params={"from": "app"})
    started = browser.post("/plan/start", data={"from": "app"}, headers=SAME_SITE)
    server.stripe.subscribe(priya, until=server.wall[0] + 30 * DAY)
    _send(server, checkout_completed(priya))
    back = browser.get("/plan", params={"from": "app", "paid": "1"})

    assert "Start your plan" in page.text
    assert "<input type='hidden' name='from' value='app'>" in page.text
    assert started.status_code == 303
    assert server.stripe.checkouts[0]["success_url"] == f"{WEBSITE}/plan?from=app&paid=1"
    assert "<h1>Payment received</h1>" in back.text and "Atlas app" in back.text
