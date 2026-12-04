"""Connecting Stripe, one `stripe` provider two ways: a Stripe admin installs Esoteria's Stripe App
in one click (Stripe Apps OAuth, the code exchanged with Esoteria's secret key from the key file,
hour-long access refreshed with a refresh token Stripe rotates), or any rep pastes a restricted,
agent-tagged key their admin made, tested with one read of the account it is for. Either way the
connection is the Stripe account. Without Esoteria's app in the key file only the key is offered.
Stripe is off until the profile switches it on."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import query, run_tool, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_stripe import (
    AUTHORIZE_URL,
    CLIENT_ID,
    TOKEN_LIFE,
    FakeStripe,
    StripeAccount,
)

ACME = StripeAccount("acct_acme", "Billing@Acme.com", "Acme Inc")
KEY = "rk_test_atlas_acme_0123456789"
RETURN = "http://testserver/oauth/callback"


def stripe(rpc: Rpc) -> dict[str, object]:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "stripe")


def add_key(rpc: Rpc, key: str = KEY) -> dict[str, object]:
    return rpc.call("connection.add_key", {"connector": "stripe", "key": key, "settings": {}})


def install(rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe) -> str:
    """An admin of Acme's Stripe installs Esoteria's app: the page the browser comes back to."""
    url = rpc.call("connection.start", {"provider": "stripe"})["url"]
    return browser.get("/oauth/callback", params=fake_stripe.returned(url, ACME)).text


@pytest.fixture(autouse=True)
def acme(fake_stripe: FakeStripe) -> FakeStripe:
    switch_finance(stripe=True)
    fake_stripe.add_account(ACME)
    fake_stripe.add_key(KEY, ACME.id)
    return fake_stripe


def test_stripe_is_off_until_the_profile_switches_it_on(rpc: Rpc) -> None:
    switch_finance(stripe=False)

    ids = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "stripe"})

    assert "stripe" not in ids
    assert "Stripe isn't switched on for this Atlas." in str(refused.value)


def test_stripe_sits_on_the_finance_shelf_taking_a_sign_in_or_a_restricted_key(rpc: Rpc) -> None:
    listed = stripe(rpc)

    assert {k: v for k, v in listed.items() if k != "may_draft"} == {
        "id": "stripe",
        "name": "Stripe",
        "what": "Customers, invoices, payments, subscriptions",
        "shelf": "finance",
        "connects_by": "sign_in_or_key",
        "key_help": {
            "words": (
                "In Stripe, open Developers, then API keys, and press Create restricted key."
                " Choose that an AI agent will use it, name it Atlas, and give it Read on"
                " customers, invoices, charges, payment intents, subscriptions, payment links,"
                " disputes, balance, products and prices, and Write on what Atlas may change"
                " for you. Then paste it here."
            ),
            "link": "https://dashboard.stripe.com/apikeys",
        },
        "settings": [],
        "offered": True,
        "admin_invite": True,
        "reads": (
            "your customers, invoices and whether they're paid, charges, refunds, disputes,"
            " subscriptions, payment links, products, prices and balance"
        ),
        "connections": [],
        "why": None,
        "own_app": None,
    }
    assert "each only on your yes" in str(listed["may_draft"])


def test_installing_esoterias_stripe_app_connects_the_stripe_account(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe, isolated_home: Path
) -> None:
    url: str = rpc.call("connection.start", {"provider": "stripe"})["url"]
    page = browser.get("/oauth/callback", params=fake_stripe.returned(url, ACME)).text

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    assert query(url) == {
        "client_id": CLIENT_ID,
        "redirect_uri": RETURN,
        "state": query(url)["state"],
    }
    exchange, who = fake_stripe.requests
    assert (exchange.method, exchange.path, exchange.params) == (
        "POST",
        "/v1/oauth/token",
        {"grant_type": "authorization_code", "code": "ac_1"},
    )
    assert (who.method, who.path, who.token) == ("GET", "/v1/account", "stripe-access-2")
    assert "billing@acme.com is connected. You can go back to Atlas." in page
    [connection] = stripe(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "stripe",
        "billing@acme.com",
        "Acme Inc",
    )
    assert not _files_holding(isolated_home, b"stripe-access-2", outside="credentials")


def test_stripe_not_answering_as_the_sign_in_comes_back_says_so_and_connects_nothing(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    url: str = rpc.call("connection.start", {"provider": "stripe"})["url"]
    returned = fake_stripe.returned(url, ACME)
    fake_stripe.down = True

    page = browser.get("/oauth/callback", params=returned)

    assert page.status_code == 502
    said = "Stripe didn't answer, so Atlas couldn't connect it. Start again from Atlas."
    assert said in page.text
    assert stripe(rpc)["connections"] == []


def test_a_pasted_restricted_key_connects_the_stripe_account_after_one_read_of_it(
    rpc: Rpc, fake_stripe: FakeStripe, isolated_home: Path
) -> None:
    added = add_key(rpc)

    assert added["refused"] is None
    connection = added["connection"]
    assert isinstance(connection, dict)
    assert (connection["provider"], connection["address"], connection["name"]) == (
        "stripe",
        "billing@acme.com",
        "Acme Inc",
    )
    [read] = fake_stripe.requests
    assert (read.method, read.path, read.token) == ("GET", "/v1/account", KEY)
    assert stripe(rpc)["connections"] == [connection]
    assert not _files_holding(isolated_home, KEY.encode(), outside="credentials")


def test_the_same_account_by_its_app_and_by_a_key_is_one_connection(
    rpc: Rpc, browser: TestClient, fake_stripe: FakeStripe
) -> None:
    install(rpc, browser, fake_stripe)
    add_key(rpc)

    assert len(stripe(rpc)["connections"]) == 1  # pyright: ignore[reportArgumentType] - the tile is untyped JSON


@pytest.mark.parametrize(
    ("key", "refusal"),
    [
        (
            "rk_test_typo",
            "Stripe didn't accept that key. Check you copied all of it, then try again.",
        ),
        (
            "sk_test_everything",
            "That's a secret key, which can do anything in your Stripe. Make a restricted key for"
            " Atlas instead, then paste it here.",
        ),
    ],
)
def test_a_wrong_key_or_a_secret_key_is_refused_in_plain_words_and_nothing_is_stored(
    rpc: Rpc, fake_stripe: FakeStripe, isolated_home: Path, key: str, refusal: str
) -> None:
    fake_stripe.add_key("sk_test_everything", ACME.id, agent=False)

    added = add_key(rpc, key)

    assert added == {"connection": None, "refused": refusal, "guesses": {}, "setup": None}
    assert stripe(rpc)["connections"] == []
    assert not _files_holding(isolated_home, key.encode())


@pytest.mark.parametrize("fake_stripe", [False], indirect=True)
def test_without_esoterias_stripe_app_only_the_key_is_offered(rpc: Rpc) -> None:
    listed = stripe(rpc)
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "stripe"})

    assert (listed["connects_by"], listed["offered"]) == ("key", True)
    assert "stripe" not in rpc.call("connection.list")["providers"]
    assert "Stripe isn't set up on this Atlas server yet." in str(refused.value)
    assert add_key(rpc)["refused"] is None


def test_an_hour_on_the_apps_access_is_refreshed_and_stripes_new_refresh_token_kept(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_stripe: FakeStripe,
    clock: MovableClock,
) -> None:
    install(rpc, browser, fake_stripe)
    clock.now += TOKEN_LIFE
    run_tool(fake_openai, rpc, "RunFinanceRead", {"app": "stripe", "action": "balance_get"})
    clock.now += TOKEN_LIFE

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "stripe", "action": "balance_get"}
    )

    assert "error" not in result
    first, second = fake_stripe.refreshes
    assert first.params["refresh_token"] == "stripe-refresh-2"
    assert second.params["refresh_token"] == "stripe-refresh-3"
    assert [r.token for r in fake_stripe.requests if r.path == "/v1/balance"] == [
        "stripe-access-3",
        "stripe-access-4",
    ]


def test_an_uninstalled_app_asks_the_rep_to_reconnect_stripe(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_stripe: FakeStripe,
    clock: MovableClock,
) -> None:
    install(rpc, browser, fake_stripe)
    fake_stripe.uninstall(ACME.id)
    clock.now += TOKEN_LIFE

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "stripe", "action": "balance_get"}
    )

    assert "needs reconnecting" in result["problems"][0]["problem"]
    [connection] = stripe(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert connection["state"] == "needs_reconnect"


def test_removing_stripe_forgets_its_key(
    rpc: Rpc, fake_stripe: FakeStripe, isolated_home: Path
) -> None:
    connection = add_key(rpc)["connection"]
    assert isinstance(connection, dict)

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert stripe(rpc)["connections"] == []
    assert not _files_holding(isolated_home, KEY.encode())


def _files_holding(home: Path, secret: bytes, outside: str | None = None) -> list[Path]:
    """Every file under `home` holding `secret`, but those in the folder named `outside`."""
    return [
        path
        for path in home.rglob("*")
        if path.is_file()
        and secret in path.read_bytes()
        and (outside is None or outside not in path.parts)
    ]
