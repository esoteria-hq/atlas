"""Connecting Pipedrive: Pipedrive's page, the sign-in's return finding the rep's own Pipedrive user
in their company's account at the API address the token came with, one connection per account and
user, listing it with its account, and removing it (Atlas signed out at Pipedrive first)."""

import base64
from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from atlas.crm_account import CrmAccount
from atlas.integrations.tokens import read_private
from atlas.store.connections import list_connections
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_pipedrive import CLIENT_ID, CLIENT_SECRET, FakePipedrive, PipedriveUser

MAYA = PipedriveUser(9101, "Maya@Northwind.io", "Maya Chen")
JORDAN = PipedriveUser(9102, "jordan@northwind.io", "Jordan Lee")
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0
BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()


def pipedrive_query(rpc: Rpc) -> dict[str, str]:
    """Press Connect Pipedrive: the query on Pipedrive's page's link."""
    url: str = rpc.call("connection.start", {"provider": "pipedrive"})["url"]
    return dict(parse_qsl(urlsplit(url).query))


def connect_pipedrive(
    rpc: Rpc, browser: TestClient, fake: FakePipedrive, user: PipedriveUser
) -> str:
    """Connect Pipedrive as `user` through Pipedrive's page; the page's text."""
    code = f"code-{user.id}-{len(fake.requests)}"
    fake.accept_code(code, user)
    state = pipedrive_query(rpc)["state"]
    return browser.get("/oauth/callback", params={"code": code, "state": state}).text


def test_connect_pipedrive_opens_pipedrives_page(rpc: Rpc) -> None:
    url: str = rpc.call("connection.start", {"provider": "pipedrive"})["url"]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "oauth.pipedrive.com",
        "/oauth/authorize",
    )
    # Pipedrive takes the scopes set on Atlas's app, and no PKCE.
    assert set(query) == {"client_id", "redirect_uri", "state"}
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == "http://testserver/oauth/callback"
    assert query["state"].startswith("v1.")


def test_coming_back_from_pipedrive_connects_the_reps_own_pipedrive_user(
    rpc: Rpc, browser: TestClient, fake_pipedrive: FakePipedrive, isolated_home: Path
) -> None:
    fake_pipedrive.user(JORDAN)
    fake_pipedrive.accept_code("code-1", MAYA)
    state = pipedrive_query(rpc)["state"]

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 200
    said = "maya@northwind.io in Pipedrive (Northwind) is connected. You can go back to Atlas."
    assert said in page.text
    exchange, me = fake_pipedrive.requests
    assert (exchange.method, str(exchange.url)) == (
        "POST",
        "https://oauth.pipedrive.com/oauth/token",
    )
    assert exchange.headers["authorization"] == BASIC
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "redirect_uri": "http://testserver/oauth/callback",
    }
    # Who signed in is asked where the token said the account's API is.
    assert str(me.url) == "https://northwind.pipedrive.com/api/v1/users/me"
    assert me.headers["authorization"] == "Bearer pipedrive-access-1"
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "pipedrive",
        "address": "maya@northwind.io",
        "name": "Maya Chen",
        "state": "connected",
        "products": [],
        "problem": None,
        "workspace": None,
        "crm_account": {"id": "7701", "name": "Northwind"},
        "settings": {},
        "notice": None,
        "connected_by": None,
    }
    with closing(connect()) as database:
        [stored_connection] = list_connections(database)
    assert stored_connection.crm == CrmAccount(
        "7701", "Northwind", "https://northwind.pipedrive.com", "9101"
    )
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["access_token"], stored["refresh_token"]) == (
        "pipedrive-access-1",
        "pipedrive-refresh-1",
    )
    assert stored["expires_at"] == NOW + 3599


def test_the_same_pipedrive_user_connecting_again_updates_its_one_connection(
    rpc: Rpc, browser: TestClient, fake_pipedrive: FakePipedrive
) -> None:
    connect_pipedrive(rpc, browser, fake_pipedrive, MAYA)
    [first] = rpc.call("connection.list")["connections"]

    connect_pipedrive(rpc, browser, fake_pipedrive, PipedriveUser(9101, MAYA.email, "Maya C"))

    [again] = rpc.call("connection.list")["connections"]
    assert (again["id"], again["name"]) == (first["id"], "Maya C")


def test_removing_pipedrive_signs_atlas_out_at_pipedrive_then_forgets_it(
    rpc: Rpc, browser: TestClient, fake_pipedrive: FakePipedrive, isolated_home: Path
) -> None:
    connect_pipedrive(rpc, browser, fake_pipedrive, MAYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    [revoke] = [r for r in fake_pipedrive.requests if r.url.path == "/oauth/revoke"]
    assert revoke.headers["authorization"] == BASIC
    assert revoke.form == {"token": "pipedrive-refresh-1", "token_type_hint": "refresh_token"}
    assert fake_pipedrive.revoked == ["pipedrive-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()
