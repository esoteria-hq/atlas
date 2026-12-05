"""Connecting Hunter, the first app of the apps table to sign in through its MCP server: its tile
on Find people, the profile registering itself with Hunter's sign-in server once, Hunter's page
asked for with PKCE and the resource Hunter's metadata names, the sign-in's return reading who
signed in through Hunter's MCP server, one connection per Hunter team and user, and removing it."""

from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import apps
from atlas.integrations.tokens import read_private
from tests.api import app_sign_ins
from tests.api.app_sign_ins import connect_app, query
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_mcp_vendor import TOKEN_LIFE, FakeMcpVendor, VendorUser

type Json = dict[str, Any]

PRIYA = VendorUser("Priya@Acme.com", name="Priya Rao", team="1001")
RETURN = "http://testserver/oauth/callback"
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def start(rpc: Rpc) -> str:
    return app_sign_ins.start(rpc, "hunter")


def test_hunter_sits_on_find_people_saying_what_atlas_reads_and_may_change_there(
    rpc: Rpc,
) -> None:
    connectors = rpc.call("connector.list")["connectors"]

    assert [c["id"] for c in connectors if c["shelf"] == "find_people"] == [
        "apollo",
        "hunter",
        "prospeo",
        "rocketreach",
        "anymailfinder",
        "findymail",
        "signalhire",
        "tomba",
        "icypeas",
    ]
    assert next(c for c in connectors if c["id"] == "hunter") == {
        "id": "hunter",
        "name": "Hunter",
        "what": "Finds work emails, on your credits",
        "shelf": "find_people",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "reads": "people and their emails at a company, your leads and lists, and your credits",
        "may_draft": "Changes to your leads and lists you ask for, email lookups, which spend"
        " your credits, and sequences, which start only on your yes",
        "admin_invite": False,
        "connections": [],
        "own_app": None,
        "why": None,
    }


def test_connect_hunter_registers_this_profile_with_hunters_sign_in_server_then_opens_its_page(
    rpc: Rpc, fake_hunter: FakeMcpVendor
) -> None:
    url = start(rpc)

    at_path, at_root, server, registration = fake_hunter.requests
    # Hunter serves its resource's metadata only at its host's root.
    assert [(r.method, str(r.url)) for r in (at_path, at_root, server)] == [
        ("GET", "https://mcp.hunter.io/.well-known/oauth-protected-resource/mcp"),
        ("GET", "https://mcp.hunter.io/.well-known/oauth-protected-resource"),
        ("GET", "https://hunter.io/.well-known/oauth-authorization-server"),
    ]
    assert str(registration.url) == "https://hunter.io/oauth/register"
    assert registration.body == {
        "client_name": "Atlas",
        "redirect_uris": [RETURN],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "none",
        "scope": "read write",
    }
    parts, asked = urlsplit(url), query(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == "https://hunter.io/oauth/authorize"
    assert asked == {
        "client_id": "hunter-client-1",
        "redirect_uri": RETURN,
        "response_type": "code",
        "scope": "read write",
        "state": asked["state"],
        "code_challenge": asked["code_challenge"],
        "code_challenge_method": "S256",
        # The resource Hunter's metadata names: its MCP server's host.
        "resource": "https://mcp.hunter.io",
    }
    assert asked["state"].startswith("v1.")


def test_coming_back_from_hunter_connects_the_rep_as_who_hunters_account_tool_says(
    rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor, isolated_home: Path
) -> None:
    url = start(rpc)
    code = fake_hunter.sign_in(url, PRIYA)
    fake_hunter.requests.clear()

    page = browser.get("/oauth/callback", params={"code": code, "state": query(url)["state"]})

    assert page.status_code == 200
    assert "priya@acme.com is connected. You can go back to Atlas." in page.text
    exchange = fake_hunter.requests[0]
    assert str(exchange.url) == "https://hunter.io/oauth/token"
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": RETURN,
        "client_id": "hunter-client-1",
        "code_verifier": exchange.form["code_verifier"],
        "resource": "https://mcp.hunter.io",
    }
    assert fake_hunter.tool_calls == [("Get-Account-Details", {})]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "hunter",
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
    connectors = {c["id"]: c for c in rpc.call("connector.list")["connectors"]}
    assert connectors["hunter"]["connections"] == [connection]
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["access_token"], stored["refresh_token"]) == (
        "hunter-access-1",
        "hunter-refresh-1",
    )
    assert stored["expires_at"] == NOW + TOKEN_LIFE.total_seconds()


def test_the_same_hunter_user_again_updates_their_connection_and_another_team_adds_one(
    rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor
) -> None:
    connect_app(rpc, browser, fake_hunter, PRIYA)
    [first] = rpc.call("connection.list")["connections"]

    connect_app(rpc, browser, fake_hunter, VendorUser("priya@acme.com", "Priya R", "1001"))
    connect_app(rpc, browser, fake_hunter, VendorUser("priya@acme.com", team="2002"))

    connections = rpc.call("connection.list")["connections"]
    assert [(c["id"] == first["id"], c["address"], c["name"]) for c in connections] == [
        (True, "priya@acme.com", "Priya R"),
        (False, "priya@acme.com", ""),
    ]
    assert len(fake_hunter.registrations) == 1


def test_an_app_that_cant_say_who_signed_in_keeps_one_connection_a_new_sign_in_replaces(
    rpc: Rpc,
    browser: TestClient,
    fake_hunter: FakeMcpVendor,
    isolated_home: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hunter = apps.app_named("hunter")
    assert hunter is not None
    monkeypatch.setattr(apps, "APPS", (replace(hunter, who_signed_in=None),))

    page = connect_app(rpc, browser, fake_hunter, PRIYA)
    [first] = rpc.call("connection.list")["connections"]
    connect_app(rpc, browser, fake_hunter, VendorUser("sam@acme.com", "Sam Lee", "2002"))

    assert "Your Hunter account is connected. You can go back to Atlas." in page
    assert fake_hunter.tool_calls == []
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["id"], connection["address"], connection["name"]) == (first["id"], "", "")
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert stored["access_token"] == "hunter-access-2"


def test_removing_hunter_forgets_its_tokens_as_hunter_has_no_way_to_sign_atlas_out(
    rpc: Rpc, browser: TestClient, fake_hunter: FakeMcpVendor, isolated_home: Path
) -> None:
    connect_app(rpc, browser, fake_hunter, PRIYA)
    [connection] = rpc.call("connection.list")["connections"]
    fake_hunter.requests.clear()

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_hunter.requests == []
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()


def test_hunter_not_answering_when_the_rep_presses_connect_says_so(
    rpc: Rpc, fake_hunter: FakeMcpVendor
) -> None:
    fake_hunter.down = True

    with pytest.raises(RpcError) as refused:
        start(rpc)

    assert refused.value.message == "Hunter didn't answer, so Atlas can't open its page. Try again."
