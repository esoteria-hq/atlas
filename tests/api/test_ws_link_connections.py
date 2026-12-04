"""Connecting Link: the rep signs in to their own Link wallet at login.link.com with Esoteria's
confidential Link client (OAuth 2.0 with PKCE, Esoteria's Stripe publishable key on the page and
as the token endpoint's bearer), allowing purchases and who they are. Its connector says Link pays
only for customers in the US and Canada. Atlas reads the rep's limits and saved cards there and
changes nothing through ProposeFinanceChange. Without Esoteria's client in the key file Link isn't
offered; it is off until the profile switches it on."""

from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import query, run_tool, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_link import (
    AUTHORIZE_URL,
    CLIENT_ID,
    CLIENT_SECRET,
    LOGIN_HOST,
    PUBLISHABLE_KEY,
    SCOPES,
    FakeLink,
    LinkCard,
    LinkUser,
)
from tests.fakes.fake_openai import FakeOpenAI

VISA = LinkCard("csmrpd_visa", "visa", "4242", nickname="Work Visa", is_default=True)
AMEX = LinkCard("csmrpd_amex", "amex", "0005", nickname="Personal")
MAYA = LinkUser("lnkusr_maya", "Maya@Acme.com", "Maya Patel", cards=(VISA, AMEX))
RETURN = "http://testserver/oauth/callback"


def link(rpc: Rpc) -> dict[str, object]:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "link")


def connect(rpc: Rpc, browser: TestClient, fake: FakeLink, *, scopes: str = SCOPES) -> str:
    url = rpc.call("connection.start", {"provider": "link"})["url"]
    return browser.get("/oauth/callback", params=fake.returned(url, MAYA, scopes=scopes)).text


@pytest.fixture(autouse=True)
def maya(fake_link: FakeLink) -> FakeLink:
    switch_finance(link=True)
    fake_link.add_user(MAYA)
    return fake_link


def test_link_is_off_until_the_profile_switches_it_on(rpc: Rpc) -> None:
    switch_finance(link=False)

    ids = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "link"})

    assert "link" not in ids
    assert "Link isn't switched on for this Atlas." in str(refused.value)


def test_link_sits_on_the_finance_shelf_and_says_it_pays_only_in_the_us_and_canada(
    rpc: Rpc,
) -> None:
    assert link(rpc) == {
        "id": "link",
        "name": "Link",
        "what": "Buys with your Link wallet, each on your Allow",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "admin_invite": False,
        "reads": "your saved cards and your agent spending limits",
        "may_draft": (
            "Purchases Atlas fills on its cloud computer, each only after you tap Allow in Link."
            " Link pays only for customers in the US and Canada"
        ),
        "connections": [],
        "own_app": None,
        "why": None,
    }


def test_signing_in_with_pkce_and_esoterias_client_connects_the_reps_wallet(
    rpc: Rpc, browser: TestClient, maya: FakeLink
) -> None:
    url: str = rpc.call("connection.start", {"provider": "link"})["url"]
    page = browser.get("/oauth/callback", params=maya.returned(url, MAYA)).text

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    asked = query(url)
    assert asked == {
        "client_id": CLIENT_ID,
        "key": PUBLISHABLE_KEY,
        "redirect_uri": RETURN,
        "response_type": "code",
        "scope": SCOPES,
        "state": asked["state"],
        "code_challenge": asked["code_challenge"],
        "code_challenge_method": "S256",
    }
    exchange, who = maya.requests
    assert (exchange.host, exchange.path, exchange.token) == (
        LOGIN_HOST,
        "/auth/token",
        PUBLISHABLE_KEY,
    )
    assert exchange.body is not None
    assert (exchange.body["client_id"], exchange.body["client_secret"]) == (
        CLIENT_ID,
        CLIENT_SECRET,
    )
    assert exchange.body.keys() == {
        "grant_type", "code", "redirect_uri", "code_verifier", "client_id", "client_secret"
    }  # fmt: skip
    assert (who.path, who.token.startswith("liwltoken_")) == ("/userinfo", True)
    assert "maya@acme.com is connected. You can go back to Atlas." in page
    [connection] = link(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["address"], connection["name"]) == ("maya@acme.com", "Maya Patel")


def test_a_sign_in_that_withholds_payments_connects_nothing_and_says_why(
    rpc: Rpc, browser: TestClient, maya: FakeLink
) -> None:
    page = connect(rpc, browser, maya, scopes="userinfo:read")

    assert "Not connected" in page
    assert (
        "You didn't let Atlas ask Link for cards, so it couldn't buy anything. Connect again and"
        " allow payments."
    ) in page
    assert link(rpc)["connections"] == []


def test_the_reps_limits_and_saved_cards_are_read_as_money_and_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, maya: FakeLink
) -> None:
    connect(rpc, browser, maya)

    me, _ = run_tool(fake_openai, rpc, "RunFinanceRead", {"app": "link", "action": "me"})
    cards, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "link", "action": "payment_methods_list"}
    )

    [account] = me["accounts"]
    limits = account["response"]["agent_wallet_spend_limits"]
    assert account["account"] == "maya@acme.com (Link)"
    assert limits["per_transaction"]["limit"] == {
        "amount_minor": 50000,
        "currency": "USD",
        "display": "$500.00",
    }
    assert limits["daily"]["remaining"]["display"] == "$500.00"
    assert limits["thirty_day"]["limit"]["display"] == "$20,000.00"
    shown = cards["accounts"][0]["response"]["payment_details"]
    assert [(c["card_details"]["brand"], c["card_details"]["last4"]) for c in shown] == [
        ("visa", "4242"),
        ("amex", "0005"),
    ]


def test_finance_change_in_link_is_refused_with_where_buying_goes(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, maya: FakeLink
) -> None:
    connect(rpc, browser, maya)

    result, _ = run_tool(
        fake_openai,
        rpc,
        "ProposeFinanceChange",
        {"app": "link", "action": "card_nickname_set", "arguments": {}},
    )

    assert result["error"] == (
        "Atlas changes nothing in Link. To buy something with Link, fill the checkout on the cloud"
        " computer, then call RequestCardPurchase: the user allows the purchase in Link."
    )


@pytest.mark.parametrize("fake_link", [False], indirect=True)
def test_without_esoterias_link_client_link_is_listed_but_not_offered(rpc: Rpc) -> None:
    listed = link(rpc)
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "link"})

    assert listed["offered"] is False
    assert "Link isn't set up on this Atlas server yet." in str(refused.value)
