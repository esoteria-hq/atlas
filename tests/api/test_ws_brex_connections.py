"""Connecting Brex: the profile registers itself with Brex's sign-in server, Brex's page asked for
with PKCE and only the scopes Atlas's Brex actions need, the sign-in's return reading who signed
in through Brex's MCP server, one connection per Brex user; Brex on the Finance shelf, gone from
it and refused when the profile switches Brex off; removing it signs Atlas out there. A sign-in
server whose issuer ends in a slash, or whose page address already has a query, still works."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.integrations.tokens import read_private
from tests.api.finance_chat import connect_brex, query, start, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_brex import (
    AUTHORIZE_URL,
    ISSUER,
    MCP_URL,
    REGISTER_URL,
    TOKEN_LIFE,
    BrexUser,
    FakeBrex,
)

PRIYA = BrexUser("bu-priya", "Priya@Acme.com", "Priya", "Rao")
RETURN = "http://testserver/oauth/callback"
# What Atlas's Brex actions need: who signed in, cards, card expenses (reading them, and the
# memo, attendees and receipts on a card), limits, trips and the business accounts. Never card
# management or bills.
ATLAS_SCOPES = {
    "openid",
    "offline_access",
    "email",
    "users.readonly",
    "cards.readonly",
    "expenses.card.readonly",
    "expenses.card",
    "budgets.readonly",
    "travel.trips.readonly",
    "accounts.cash.readonly",
}
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def test_connect_brex_registers_this_profile_with_brex_then_opens_its_page(
    rpc: Rpc, fake_brex: FakeBrex
) -> None:
    url = start(rpc)

    resource, server, registration = fake_brex.requests
    assert str(resource.url) == f"{ISSUER}/.well-known/oauth-protected-resource/mcp"
    assert str(server.url) == f"{ISSUER}/.well-known/oauth-authorization-server"
    assert str(registration.url) == REGISTER_URL
    assert registration.body["redirect_uris"] == [RETURN]
    assert registration.body["token_endpoint_auth_method"] == "none"
    assert set(registration.body["scope"].split()) == ATLAS_SCOPES
    parts, asked = urlsplit(url), query(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    assert asked == {
        "client_id": "brex-client-1",
        "redirect_uri": RETURN,
        "response_type": "code",
        "scope": asked["scope"],
        "state": asked["state"],
        "code_challenge": asked["code_challenge"],
        "code_challenge_method": "S256",
        "resource": MCP_URL,
    }
    assert set(asked["scope"].split()) == ATLAS_SCOPES


def test_coming_back_from_brex_connects_the_rep_as_their_brex_user(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex, isolated_home: Path
) -> None:
    page = connect_brex(rpc, browser, fake_brex, PRIYA)

    assert "priya@acme.com is connected. You can go back to Atlas." in page
    assert [(tool, arguments) for tool, arguments, _ in fake_brex.tool_calls] == [
        ("get_user_myself", {})
    ]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "brex",
        "address": "priya@acme.com",
        "name": "Priya Rao",
        "state": "connected",
        "products": [],
        "problem": None,
        "workspace": None,
        "crm_account": None,
        "settings": {},
        "notice": None,
        "connected_by": None,
    }
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["access_token"], stored["refresh_token"]) == ("brex-access-1", "brex-refresh-1")
    assert stored["expires_at"] == NOW + TOKEN_LIFE.total_seconds()


def test_the_same_brex_user_again_is_one_connection_and_another_user_adds_one(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    connect_brex(rpc, browser, fake_brex, BrexUser("bu-priya", "priya@acme.com", "Priya", "R"))
    connect_brex(rpc, browser, fake_brex, BrexUser("bu-other", "priya@globex.com", "Priya"))

    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}
    assert [(c["address"], c["name"]) for c in connectors["brex"]["connections"]] == [
        ("priya@acme.com", "Priya R"),
        ("priya@globex.com", "Priya"),
    ]


def test_brex_sits_on_the_finance_shelf_offered_as_a_sign_in(rpc: Rpc) -> None:
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}

    brex = connectors["brex"]
    assert (brex["name"], brex["shelf"], brex["connects_by"], brex["offered"]) == (
        "Brex",
        "finance",
        "sign_in",
        True,
    )
    assert brex["reads"] == "your card expenses, cards, limits, trips and business accounts"
    assert (
        brex["may_draft"] == "Memos, attendees and receipts on your expenses, each only on your yes"
    )
    assert "brex" in rpc.call("connection.list")["providers"]


def test_brex_switched_off_is_left_off_the_connectors_page_and_wont_start_a_sign_in(
    rpc: Rpc, fake_brex: FakeBrex
) -> None:
    switch_finance(brex=False)

    connectors = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        start(rpc)

    assert "brex" not in connectors
    assert "brex" not in rpc.call("connection.list")["providers"]
    assert refused.value.message == "Brex isn't switched on for this Atlas."
    assert fake_brex.requests == []


def test_a_sign_in_server_whose_issuer_ends_in_a_slash_and_whose_page_has_a_query_works(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    fake_brex.issuer_ends_with_slash = True
    fake_brex.authorize_query = "auth_level=auto"

    url = start(rpc)
    page = connect_brex(rpc, browser, fake_brex, PRIYA)

    assert url.count("?") == 1
    assert query(url)["auth_level"] == "auto"
    assert "priya@acme.com is connected." in page


def test_removing_brex_signs_atlas_out_there_and_forgets_its_tokens(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex, isolated_home: Path
) -> None:
    connect_brex(rpc, browser, fake_brex, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_brex.revoked == ["brex-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()
