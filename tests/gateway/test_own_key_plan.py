"""The Own-key plan beside the full Plan: Start your Atlas offers both at Stripe's prices, Checkout
pays the one chosen, Stripe's events set which the Plan is, and the gateway names it to the
profile."""

import sqlite3

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.fakes.fake_billing_stripe import (
    OWN_KEY_PRICE,
    PRICE,
    as_body,
    checkout_completed,
    event,
    signed,
)
from tests.fakes.fake_openid import google
from tests.gateway.servers import WEBSITE, Server, account_id, bearer
from tests.gateway.test_invite_pages import WINDOWS, dana, guest_browser, invite_of
from tests.gateway.test_paying import on_free_week
from tests.gateway.test_sign_in import sign_in

DAY = 86_400.0
SAME_SITE = {"Origin": WEBSITE}
FULL = "Atlas's AI included"
OWN = (
    "Bring your own AI key: OpenAI, Anthropic (Claude) or OpenRouter. You add it in Atlas,"
    " under Settings › Model."
)


@pytest.fixture
def browser(server: Server) -> TestClient:
    """priya@acme.com, signed in at the website, with no Plan, on a server offering both Plans."""
    server.own_key_price = OWN_KEY_PRICE
    server.issuers.who = google("priya@acme.com")
    signed_in = server.website()
    sign_in(signed_in, server)
    return signed_in


def _account(server: Server) -> str:
    account = server.accounts().account_for_email("priya@acme.com")
    assert account is not None
    return account.id


def _send(server: Server, sent: dict[str, object]) -> None:
    body = as_body(sent)
    answered = server.gateway().post(
        "/stripe/events",
        content=body,
        headers={"Stripe-Signature": signed(body, at=server.wall[0])},
    )
    assert answered.status_code == 200


def _paid(server: Server, price: str) -> str:
    """priya paid `price` and her Atlas, alice, is built; her desktop's key."""
    account = _account(server)
    server.stripe.subscribe(account, until=server.wall[0] + 30 * DAY, price=price)
    _send(server, checkout_completed(account))
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.give_profile(account, "alice")
    _, key = accounts.add_device(account, "desktop", "Priya's MacBook")
    return key


def test_start_your_atlas_offers_both_plans_at_stripes_prices(browser: TestClient) -> None:
    page = browser.get("/plan").text

    assert "$259 a month" in page and FULL in page
    assert "$129 a month" in page and OWN in page
    assert "name='runs_on' value='own-key'" in page


def test_only_the_full_plan_is_offered_where_the_own_key_price_isnt_set(
    server: Server, browser: TestClient
) -> None:
    server.own_key_price = None

    page = browser.get("/plan").text

    assert "$259 a month" in page and FULL in page
    assert "own-key" not in page and "Bring your own AI key" not in page


def test_choosing_the_own_key_plan_opens_checkout_with_its_price(
    server: Server, browser: TestClient
) -> None:
    started = browser.post("/plan/start", data={"runs_on": "own-key"}, headers=SAME_SITE)
    full = browser.post("/plan/start", data={"runs_on": "atlas-key"}, headers=SAME_SITE)
    unsaid = browser.post("/plan/start", headers=SAME_SITE)

    assert (started.status_code, full.status_code, unsaid.status_code) == (303, 303, 303)
    assert [made["line_items[0][price]"] for made in server.stripe.checkouts] == [
        OWN_KEY_PRICE,
        PRICE,
        PRICE,
    ]


def test_the_own_key_plan_where_it_isnt_offered_is_said_and_nothing_is_charged(
    server: Server, browser: TestClient
) -> None:
    server.own_key_price = None

    refused = browser.post("/plan/start", data={"runs_on": "own-key"}, headers=SAME_SITE)

    assert "The plan on your own AI key isn't offered here." in refused.text
    assert server.stripe.checkouts == []


def test_paying_the_own_key_price_makes_the_own_key_plan_and_the_profile_is_told(
    server: Server, browser: TestClient
) -> None:
    key = _paid(server, OWN_KEY_PRICE)
    forged = {"X-Atlas-Plan": "atlas-key"}

    plan = server.accounts().plans.of(_account(server))
    seen = server.gateway().get("/whoami/device", headers={**bearer(key), **forged}).json()
    with server.gateway().websocket_connect(
        "/echo", subprotocols=[f"atlas-bearer.{key}"]
    ) as socket:
        socket.send_text("plan")
        on_the_socket = socket.receive_text()

    assert plan is not None and (plan.kind, plan.runs_on) == ("paid", "own-key")
    assert (seen["plan"], on_the_socket) == ("own-key", "own-key")
    assert "Paid, on your own AI key." in browser.get("/plan").text


def test_the_apps_plan_read_says_the_price_of_the_plan_the_account_is_on(
    server: Server, browser: TestClient
) -> None:
    key = _paid(server, OWN_KEY_PRICE)

    read = server.gateway().get("/account/plan", headers=bearer(key)).json()

    assert read["price"] == "$129 a month"


def test_paying_the_full_price_runs_on_atlas_key_whatever_the_client_says(
    server: Server, browser: TestClient
) -> None:
    key = _paid(server, PRICE)

    seen = server.gateway().get(
        "/whoami/device", headers={**bearer(key), "X-Atlas-Plan": "own-key"}
    )

    assert seen.json()["plan"] == "atlas-key"
    assert "on your own AI key" not in browser.get("/plan").text


def test_a_free_plan_runs_on_atlas_key(server: Server) -> None:
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    account_id(accounts, "alice")

    seen = server.gateway().get("/whoami/device", headers=bearer("alice-token")).json()

    assert seen["plan"] == "atlas-key"


def test_events_again_keep_the_plan_stripe_says_it_pays(
    server: Server, browser: TestClient
) -> None:
    _paid(server, OWN_KEY_PRICE)
    renewed = server.stripe.subscriptions["sub_1"]

    _send(server, event("customer.subscription.updated", renewed, event_id="evt_2"))
    _send(server, event("customer.subscription.updated", renewed, event_id="evt_2"))

    plan = server.accounts().plans.of(_account(server))
    assert plan is not None and plan.runs_on == "own-key"


def test_a_new_own_key_price_leaves_a_subscriber_on_the_plan_they_started(
    server: Server, browser: TestClient
) -> None:
    key = _paid(server, OWN_KEY_PRICE)
    server.own_key_price = "price_own_key_2026"

    _send(
        server,
        event(
            "customer.subscription.updated",
            server.stripe.subscriptions["sub_1"],
            event_id="evt_2",
        ),
    )

    plan = server.accounts().plans.of(_account(server))
    seen = server.gateway().get("/whoami/device", headers=bearer(key)).json()
    assert plan is not None and plan.runs_on == "own-key" and seen["plan"] == "own-key"


def test_an_accounts_open_socket_closes_when_its_plan_moves_to_the_other_key(
    server: Server, browser: TestClient
) -> None:
    account = _account(server)
    accounts = server.accounts()
    accounts.plans.give_free(account, server.wall[0] + DAY)
    accounts.set_profile_token("alice", "alice-token")
    accounts.give_profile(account, "alice")
    _, key = accounts.add_device(account, "desktop", "Priya's MacBook")
    gateway = server.gateway()

    with gateway.websocket_connect("/echo", subprotocols=[f"atlas-bearer.{key}"]) as socket:
        socket.send_text("plan")
        assert socket.receive_text() == "atlas-key"
        server.wall[0] += 2 * DAY
        server.stripe.subscribe(account, until=server.wall[0] + 30 * DAY, price=OWN_KEY_PRICE)
        body = as_body(checkout_completed(account))
        gateway.post(
            "/stripe/events",
            content=body,
            headers={"Stripe-Signature": signed(body, at=server.wall[0])},
        )
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_text()

    assert closed.value.code == 1008


def test_a_guest_who_pays_for_the_own_key_plan_mid_week_moves_to_their_own_key(
    server: Server,
) -> None:
    # The free week runs on Atlas's key; the letter before it ends sends the guest to /plan to
    # pay, and paying then must replace the week, not be cancelled as a second Plan.
    server.own_key_price = OWN_KEY_PRICE
    code = invite_of(server)
    guest = guest_browser(server, code, WINDOWS)
    guest.get(f"/invite/{code}/join")
    guest.post("/invite/start", headers=SAME_SITE)
    account = dana(server)
    accounts = server.accounts()
    accounts.set_profile_token("alice", "alice-token")
    accounts.give_profile(account, "alice")
    _, key = accounts.add_device(account, "desktop", "Dana's MacBook")
    gateway = server.gateway()
    server.wall[0] += 3 * DAY

    yours = guest.get("/plan").text
    started = guest.post("/plan/start", data={"runs_on": "own-key"}, headers=SAME_SITE)
    with gateway.websocket_connect("/echo", subprotocols=[f"atlas-bearer.{key}"]) as socket:
        socket.send_text("plan")
        assert socket.receive_text() == "atlas-key"
        server.stripe.subscribe(account, until=server.wall[0] + 30 * DAY, price=OWN_KEY_PRICE)
        body = as_body(checkout_completed(account))
        paid = gateway.post(
            "/stripe/events",
            content=body,
            headers={"Stripe-Signature": signed(body, at=server.wall[0])},
        )
        # Not cancelled as a second Plan beside the week: else the socket would stay open.
        assert paid.status_code == 200 and server.stripe.cancelled == []
        with pytest.raises(WebSocketDisconnect):
            socket.receive_text()

    plan = server.accounts().plans.of(account)
    seen = gateway.get("/whoami/device", headers=bearer(key)).json()
    assert "Free until" in yours and "name='runs_on' value='own-key'" in yours
    assert started.status_code == 303
    assert [made["line_items[0][price]"] for made in server.stripe.checkouts] == [OWN_KEY_PRICE]
    assert plan is not None and (plan.kind, plan.runs_on) == ("paid", "own-key")
    assert seen["plan"] == "own-key"


def test_a_guest_held_at_their_allowance_chooses_the_own_key_plan_from_the_app_and_goes_back(
    server: Server, browser: TestClient
) -> None:
    # The app's Start a plan on the allowance hold opens /plan?from=app: each Plan is offered in
    # the week's place, the choice carried through Checkout, ending back in the app.
    priya = on_free_week(server)

    page = browser.get("/plan", params={"from": "app"}).text
    started = browser.post(
        "/plan/start", data={"from": "app", "runs_on": "own-key"}, headers=SAME_SITE
    )
    server.stripe.subscribe(priya, until=server.wall[0] + 30 * DAY, price=OWN_KEY_PRICE)
    _send(server, checkout_completed(priya))
    back = browser.get("/plan", params={"from": "app", "paid": "1"})

    assert "Start your plan now: $259 a month" in page
    assert "Start on your own AI key now: $129 a month" in page
    assert page.count("<input type='hidden' name='from' value='app'>") == 2
    assert started.status_code == 303
    assert [made["line_items[0][price]"] for made in server.stripe.checkouts] == [OWN_KEY_PRICE]
    assert server.stripe.checkouts[0]["success_url"] == f"{WEBSITE}/plan?from=app&paid=1"
    plan = server.accounts().plans.of(priya)
    assert plan is not None and (plan.kind, plan.runs_on) == ("paid", "own-key")
    assert server.stripe.cancelled == []
    assert "<h1>Payment received</h1>" in back.text


def test_an_event_for_an_old_subscription_leaves_a_guests_free_week_alone(
    server: Server, browser: TestClient
) -> None:
    account = _account(server)
    accounts = server.accounts()
    accounts.plans.give_free(account, server.wall[0] + 7 * DAY)
    server.stripe.subscribe(account, until=server.wall[0] - DAY, price=OWN_KEY_PRICE)
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"

    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_9"
        ),
    )

    plan = server.accounts().plans.of(account)
    assert plan is not None and (plan.kind, plan.runs_on) == ("free", "atlas-key")


def test_a_free_plan_with_no_end_isnt_offered_a_price(server: Server, browser: TestClient) -> None:
    accounts = server.accounts()
    accounts.plans.give_free(_account(server), None)
    accounts.set_profile_token("alice", "alice-token")
    accounts.give_profile(_account(server), "alice")

    page = browser.get("/plan").text
    started = browser.post("/plan/start", data={"runs_on": "own-key"}, headers=SAME_SITE)

    assert "Free, from Esoteria." in page and "runs_on" not in page
    assert started.status_code == 303 and server.stripe.checkouts == []


def test_an_account_never_holds_a_profile_whose_token_the_gateway_lacks(
    server: Server, browser: TestClient
) -> None:
    # So a profile reached without its token (made before the gateway held tokens) has no
    # Account and no Plan to be told: every Plan reaches its profile in PLAN_HEADER.
    with pytest.raises(sqlite3.IntegrityError):
        server.accounts().give_profile(_account(server), "alice")


def test_your_plan_ended_offers_both_plans_to_restart(server: Server, browser: TestClient) -> None:
    _paid(server, OWN_KEY_PRICE)
    server.stripe.subscriptions["sub_1"]["status"] = "canceled"
    _send(
        server,
        event(
            "customer.subscription.deleted", server.stripe.subscriptions["sub_1"], event_id="evt_3"
        ),
    )

    page = browser.get("/plan").text

    assert "Your plan ended" in page
    assert "$259 a month" in page and "$129 a month" in page
    assert "name='runs_on' value='own-key'" in page
