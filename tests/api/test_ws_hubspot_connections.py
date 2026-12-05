"""Connecting HubSpot: HubSpot's page asking for Atlas's scopes, the sign-in's return finding the
rep's own HubSpot user, one connection per account and user, listing it with its account, and
removing it (Atlas signed out at HubSpot first)."""

from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from fastapi.testclient import TestClient

from atlas.integrations.hubspot_scopes import OPTIONAL_SALES_SCOPES
from atlas.integrations.tokens import read_private
from tests.api.rpc import Rpc
from tests.fakes.fake_hubspot import CLIENT_ID, CLIENT_SECRET, FakeHubSpot, HubSpotUser

EVERY_HUBSPOT_SCOPE = {
    "oauth",
    "crm.objects.contacts.read",
    "crm.objects.contacts.write",
    "crm.objects.companies.read",
    "crm.objects.deals.read",
    "crm.objects.deals.write",
    "crm.objects.owners.read",
    "crm.schemas.deals.read",
    "sales-email-read",
}

MAYA = HubSpotUser("301", 9001, "Maya@Northwind.io", "Maya", "Chen")
JORDAN = HubSpotUser("302", 9002, "jordan@northwind.io", "Jordan", "Lee")
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def hubspot_query(rpc: Rpc) -> dict[str, str]:
    """Press Connect HubSpot: the query on HubSpot's page's link."""
    url: str = rpc.call("connection.start", {"provider": "hubspot"})["url"]
    return dict(parse_qsl(urlsplit(url).query))


def connect_hubspot(rpc: Rpc, browser: TestClient, fake: FakeHubSpot, user: HubSpotUser) -> str:
    """Connect HubSpot as `user` through HubSpot's page; the page's text."""
    code = f"code-{user.owner_id}-{len(fake.requests)}"
    fake.accept_code(code, user)
    state = hubspot_query(rpc)["state"]
    return browser.get("/oauth/callback", params={"code": code, "state": state}).text


def test_connect_hubspot_opens_hubspots_page_asking_for_atlas_scopes(rpc: Rpc) -> None:
    url: str = rpc.call("connection.start", {"provider": "hubspot"})["url"]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert (parts.scheme, parts.netloc) == ("https", "app.hubspot.com")
    assert parts.path == "/oauth/authorize"
    assert set(query) == {"client_id", "redirect_uri", "scope", "optional_scope", "state"}
    assert query["client_id"] == CLIENT_ID
    assert set(query["scope"].split()) == EVERY_HUBSPOT_SCOPE
    assert set(query["optional_scope"].split()) == set(OPTIONAL_SALES_SCOPES)
    assert {
        "crm.objects.companies.write",
        "crm.lists.write",
        "automation.sequences.enrollments.write",
    } <= set(query["optional_scope"].split())
    assert not any(
        s.startswith("settings.")
        and s.endswith("write")
        or s.startswith("crm.schemas.")
        and s.endswith("write")
        for s in query["optional_scope"].split()
    )
    assert query["redirect_uri"] == "http://testserver/oauth/callback"
    assert query["state"].startswith("v1.")


def test_coming_back_from_hubspot_connects_the_reps_own_hubspot_user(
    rpc: Rpc, browser: TestClient, fake_hubspot: FakeHubSpot, isolated_home: Path
) -> None:
    fake_hubspot.user(JORDAN)
    fake_hubspot.accept_code("code-1", MAYA)
    state = hubspot_query(rpc)["state"]

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 200
    said = "maya@northwind.io in HubSpot (northwind.io) is connected. You can go back to Atlas."
    assert said in page.text
    exchange, token_info, owners = fake_hubspot.requests
    assert (exchange.method, str(exchange.url)) == ("POST", "https://api.hubapi.com/oauth/v3/token")
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "redirect_uri": "http://testserver/oauth/callback",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    assert str(token_info.url) == "https://api.hubapi.com/oauth/v1/access-tokens/hubspot-access-1"
    assert (owners.url.path, owners.url.params["email"]) == ("/crm/v3/owners", "Maya@Northwind.io")
    assert owners.headers["authorization"] == "Bearer hubspot-access-1"
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "hubspot",
        "address": "maya@northwind.io",
        "name": "Maya Chen",
        "state": "connected",
        "products": [],
        "problem": None,
        "workspace": None,
        "crm_account": {"id": "4512345", "name": "northwind.io"},
        "settings": {},
        "notice": None,
        "connected_by": None,
    }
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["access_token"], stored["refresh_token"]) == (
        "hubspot-access-1",
        "hubspot-refresh-1",
    )
    assert stored["expires_at"] == NOW + 30 * 60
    assert set(stored["scopes"]) == EVERY_HUBSPOT_SCOPE


def test_the_same_hubspot_user_connecting_again_updates_its_one_connection(
    rpc: Rpc, browser: TestClient, fake_hubspot: FakeHubSpot
) -> None:
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    [first] = rpc.call("connection.list")["connections"]

    renamed = HubSpotUser("301", 9001, "maya@northwind.io", "Maya", "C")
    connect_hubspot(rpc, browser, fake_hubspot, renamed)

    [again] = rpc.call("connection.list")["connections"]
    assert (again["id"], again["name"]) == (first["id"], "Maya C")


def test_removing_hubspot_signs_atlas_out_at_hubspot_then_forgets_it(
    rpc: Rpc, browser: TestClient, fake_hubspot: FakeHubSpot, isolated_home: Path
) -> None:
    connect_hubspot(rpc, browser, fake_hubspot, MAYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_hubspot.revoked == ["hubspot-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()
