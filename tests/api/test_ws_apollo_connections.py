"""Connecting Apollo: the profile registers itself with Apollo's sign-in server once and keeps
that registration, Apollo's page asked for with PKCE and only the scopes Atlas's tools need, the
sign-in's return reading who signed in through Apollo's MCP server, one connection per Apollo team
and user, Cancel, and removing it."""

import base64
import json
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.apollo_scopes import SALES_SCOPES
from atlas.integrations.providers import Providers
from atlas.integrations.tokens import read_private
from tests.api.apollo_chat import connect_apollo, query, start
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_apollo import (
    AUTHORIZE_PATH,
    ISSUER,
    MCP_URL,
    TOKEN_LIFE,
    ApolloUser,
    FakeApollo,
)
from tests.fakes.fake_openai import FakeOpenAI

type Json = dict[str, Any]

PRIYA = ApolloUser("u-priya", "Priya@Acme.com", name="Priya Rao", team_id="t-acme")
RETURN = "http://testserver/oauth/callback"
ATLAS_SCOPES = set(SALES_SCOPES)
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def test_connect_apollo_registers_this_profile_with_apollo_then_opens_its_page(
    rpc: Rpc, fake_apollo: FakeApollo
) -> None:
    url = start(rpc)

    resource, server, registration = fake_apollo.requests
    assert (resource.method, str(resource.url)) == (
        "GET",
        f"{ISSUER}/.well-known/oauth-protected-resource/mcp",
    )
    assert (server.method, str(server.url)) == (
        "GET",
        f"{ISSUER}/.well-known/oauth-authorization-server",
    )
    assert str(registration.url) == f"{ISSUER}/api/v1/oauth/applications/register_oauth_client"
    assert registration.body == {
        "client_name": "Atlas",
        "redirect_uris": [RETURN],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": registration.body["scope"],
    }
    assert set(registration.body["scope"].split()) == ATLAS_SCOPES
    parts, asked = urlsplit(url), query(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == ISSUER + AUTHORIZE_PATH
    assert asked == {
        "client_id": "apollo-client-1",
        "redirect_uri": RETURN,
        "response_type": "code",
        "scope": asked["scope"],
        "state": asked["state"],
        "code_challenge": asked["code_challenge"],
        "code_challenge_method": "S256",
        "resource": MCP_URL,
    }
    assert set(asked["scope"].split()) == ATLAS_SCOPES
    assert asked["state"].startswith("v1.")


def test_every_later_sign_in_reuses_the_profiles_registration_after_a_restart_too(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_apollo: FakeApollo
) -> None:
    start(rpc)
    start(rpc)
    with (
        rep_client(
            create_app(openai=fake_openai.client(), providers=Providers(fake_apollo.provider()))
        ) as restarted,
        restarted.websocket_connect("/ws") as socket,
    ):
        url = start(Rpc(socket))

    assert len(fake_apollo.registrations) == 1
    assert query(url)["client_id"] == "apollo-client-1"


def test_old_apollo_scope_registration_is_replaced_on_reconnect_only(
    rpc: Rpc,
    fake_apollo: FakeApollo,
    isolated_home: Path,
) -> None:
    start(rpc)
    kept = isolated_home / "credentials" / "apollo-registration.json"
    registration = read_private(kept)
    registration.pop("scopes")
    kept.write_text(json.dumps(registration))

    changed = start(rpc)
    assert query(changed)["client_id"] == "apollo-client-2"
    assert set(query(changed)["scope"].split()) >= {
        "contact_write",
        "emailer_campaigns_approve",
        "emailer_messages_send_now",
        "users_list",
    }
    assert not any("purchase" in scope or scope == "agent_task" for scope in ATLAS_SCOPES)
    assert query(start(rpc))["client_id"] == "apollo-client-2"
    assert len(fake_apollo.registrations) == 2


def test_a_sign_in_returning_to_another_address_registers_that_address_too(
    rpc: Rpc, client: TestClient, fake_apollo: FakeApollo
) -> None:
    start(rpc)
    forwarded = {"x-forwarded-host": "atlas.esoteria.ai", "x-forwarded-proto": "https"}
    with client.websocket_connect("/ws", headers=forwarded) as socket:
        url = start(Rpc(socket))

    first, second = fake_apollo.registrations
    assert second.body["redirect_uris"] == ["https://atlas.esoteria.ai/oauth/callback"]
    assert query(url)["client_id"] != query(start(rpc))["client_id"]
    assert query(start(rpc))["client_id"] == "apollo-client-1"
    assert first.body["redirect_uris"] == [RETURN]


def test_coming_back_from_apollo_connects_the_rep_as_their_apollo_team_and_user(
    rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo, isolated_home: Path
) -> None:
    url = start(rpc)
    code = fake_apollo.sign_in(url, PRIYA)
    fake_apollo.requests.clear()

    page = browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    assert page.status_code == 200
    assert "priya@acme.com is connected. You can go back to Atlas." in page.text
    exchange, initialize, initialized, profile = fake_apollo.requests
    assert str(exchange.url) == f"{ISSUER}/api/v1/oauth/token"
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": RETURN,
        "client_id": "apollo-client-1",
        "code_verifier": exchange.form["code_verifier"],
        "resource": MCP_URL,
    }
    assert [str(r.url) for r in (initialize, initialized, profile)] == [MCP_URL] * 3
    assert initialize.body["method"] == "initialize"
    assert initialize.headers["authorization"] == "Bearer apollo-access-1"
    assert initialized.body["method"] == "notifications/initialized"
    assert initialized.headers["mcp-session-id"] == profile.headers["mcp-session-id"]
    assert fake_apollo.tool_calls == [("apollo_users_api_profile", {})]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "apollo",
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
    assert (stored["access_token"], stored["refresh_token"]) == (
        "apollo-access-1",
        "apollo-refresh-1",
    )
    assert stored["expires_at"] == NOW + TOKEN_LIFE.total_seconds()
    assert set(stored["scopes"]) == ATLAS_SCOPES


def test_the_same_apollo_user_again_updates_their_connection_and_another_team_adds_one(
    rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    connect_apollo(rpc, browser, fake_apollo, PRIYA)
    [first] = rpc.call("connection.list")["connections"]

    renamed = ApolloUser("u-priya", "priya.rao@acme.com", name="Priya R", team_id="t-acme")
    connect_apollo(rpc, browser, fake_apollo, renamed)
    connect_apollo(rpc, browser, fake_apollo, ApolloUser("u-p2", "priya@acme.com", team_id="t-2"))

    connections = rpc.call("connection.list")["connections"]
    assert [(c["id"] == first["id"], c["address"], c["name"]) for c in connections] == [
        (True, "priya.rao@acme.com", "Priya R"),
        (False, "priya@acme.com", ""),
    ]
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}
    assert [c["address"] for c in connectors["apollo"]["connections"]] == [
        "priya.rao@acme.com",
        "priya@acme.com",
    ]


def test_cancel_on_apollos_page_connects_nothing_and_says_so(rpc: Rpc, browser: TestClient) -> None:
    state = query(start(rpc))["state"]

    page = browser.get("/oauth/callback", params={"error": "access_denied", "state": state})

    said = "Not connected: you said no on Apollo's page. You can connect from Atlas any time."
    assert said in page.text
    answer = rpc.call("connection.list")
    assert answer["connections"] == []
    assert answer["sign_in_problem"] == {"provider": "apollo", "text": said, "admin_link": None}


def test_a_code_apollo_refuses_connects_nothing(
    rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo
) -> None:
    state = query(start(rpc))["state"]

    page = browser.get("/oauth/callback", params={"code": "never-given", "state": state})

    assert page.status_code == 400
    assert "Start again from Atlas." in page.text
    assert fake_apollo.tool_calls == []
    assert rpc.call("connection.list")["connections"] == []


def test_apollo_not_answering_when_the_rep_presses_connect_says_so(
    rpc: Rpc, fake_apollo: FakeApollo
) -> None:
    fake_apollo.down = True

    with pytest.raises(RpcError) as refused:
        start(rpc)

    assert refused.value.message == "Apollo didn't answer, so Atlas can't open its page. Try again."
    assert rpc.call("connection.list")["connections"] == []


def test_removing_apollo_signs_atlas_out_there_and_forgets_its_tokens(
    rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo, isolated_home: Path
) -> None:
    connect_apollo(rpc, browser, fake_apollo, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_apollo.revoked == ["apollo-refresh-1"]
    [revoke] = [r for r in fake_apollo.requests if r.url.path == "/api/v1/oauth/revoke"]
    assert revoke.form == {
        "token": "apollo-refresh-1",
        "token_type_hint": "refresh_token",
        "client_id": "apollo-client-1",
    }
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()


def test_a_registration_sealed_under_a_lost_key_goes_with_the_last_connection_so_connect_works(
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connect_apollo(rpc, browser, fake_apollo, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]
    registration = isolated_home / "credentials" / "apollo-registration.json"
    sealed = registration.read_bytes()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32, 64))).decode())
    asked = len(fake_apollo.requests)

    with pytest.raises(RpcError) as shut:
        start(rpc)

    assert shut.value.message == (
        "Atlas can't open a sign-in it kept: it was sealed with a Vault key this Atlas doesn't"
        " have. Put your old Vault key back, or disconnect that app on Connectors and connect it"
        " again."
    )
    assert len(fake_apollo.requests) == asked
    assert registration.read_bytes() == sealed

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}
    assert not registration.exists()
    page = connect_apollo(rpc, browser, fake_apollo, PRIYA)

    assert "is connected" in page
    [again] = rpc.call("connection.list")["connections"]
    assert (again["address"], again["state"]) == ("priya@acme.com", "connected")
    assert len(fake_apollo.registrations) == 2


def test_removing_one_of_two_apollo_connections_keeps_the_registration_the_other_refreshes_with(
    rpc: Rpc, browser: TestClient, fake_apollo: FakeApollo, isolated_home: Path
) -> None:
    connect_apollo(rpc, browser, fake_apollo, PRIYA)
    connect_apollo(rpc, browser, fake_apollo, ApolloUser("u-p2", "priya@acme.com", team_id="t-2"))
    first, _ = rpc.call("connection.list")["connections"]

    rpc.call("connection.remove", {"connection_id": first["id"]})

    assert (isolated_home / "credentials" / "apollo-registration.json").exists()
    assert query(start(rpc))["client_id"] == "apollo-client-1"
    assert len(fake_apollo.registrations) == 1


def test_a_registration_a_lost_key_sealed_with_no_connection_left_is_made_again_at_connect(
    rpc: Rpc,
    browser: TestClient,
    fake_apollo: FakeApollo,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start(rpc)
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(range(32, 64))).decode())

    page = connect_apollo(rpc, browser, fake_apollo, PRIYA)

    assert "is connected" in page
    assert len(fake_apollo.registrations) == 2
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "connected"
