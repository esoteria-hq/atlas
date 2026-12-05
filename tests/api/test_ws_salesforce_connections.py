"""Connecting Salesforce: Salesforce's login page with PKCE, the sign-in's return finding the rep's
own Salesforce user and the org's instance, one connection per org and user, an org whose plan has
no API access refused with words that point to the CSV upload, and removing it (Atlas signed out
at Salesforce first)."""

from contextlib import closing
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas.crm_account import CrmAccount
from atlas.integrations.tokens import read_private
from atlas.store.connections import list_connections
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.fakes.fake_salesforce import (
    CLIENT_ID,
    CLIENT_SECRET,
    NORTHWIND,
    FakeSalesforce,
    SalesforceUser,
)

MAYA = SalesforceUser("005NW00000MAYA0AAA", "Maya@Northwind.io", "Maya", "Chen")
ACCESS_1 = f"{NORTHWIND.id}!salesforce-access-1"
# Unix seconds of the test clock (2026-10-09 15:00 UTC).
NOW = 1_791_558_000.0


def salesforce_query(rpc: Rpc) -> dict[str, str]:
    """Press Connect Salesforce: the query on Salesforce's login page's link."""
    url: str = rpc.call("connection.start", {"provider": "salesforce"})["url"]
    return dict(parse_qsl(urlsplit(url).query))


def test_connect_salesforce_opens_salesforces_login_page_with_pkce(rpc: Rpc) -> None:
    url: str = rpc.call("connection.start", {"provider": "salesforce"})["url"]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert (parts.scheme, parts.netloc) == ("https", "login.salesforce.com")
    assert parts.path == "/services/oauth2/authorize"
    assert set(query) == {
        "client_id",
        "redirect_uri",
        "response_type",
        "scope",
        "state",
        "code_challenge",
        "code_challenge_method",
    }
    assert (query["client_id"], query["response_type"]) == (CLIENT_ID, "code")
    assert query["scope"].split() == ["api", "refresh_token", "id"]
    assert query["redirect_uri"] == "http://testserver/oauth/callback"
    assert query["code_challenge_method"] == "S256"
    assert query["state"].startswith("v1.")


def connect_salesforce(
    rpc: Rpc, browser: TestClient, fake: FakeSalesforce, user: SalesforceUser
) -> str:
    """Connect Salesforce as `user` through Salesforce's login page; the page's text."""
    code = f"code-{user.id}-{len(fake.requests)}"
    query = salesforce_query(rpc)
    fake.accept_code(code, user, challenge=query["code_challenge"])
    return browser.get("/oauth/callback", params={"code": code, "state": query["state"]}).text


def test_coming_back_from_salesforce_connects_the_reps_own_user_in_the_orgs_instance(
    rpc: Rpc, browser: TestClient, fake_salesforce: FakeSalesforce, isolated_home: Path
) -> None:
    query = salesforce_query(rpc)
    fake_salesforce.accept_code("code-1", MAYA, challenge=query["code_challenge"])

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": query["state"]})

    assert page.status_code == 200
    said = "maya@northwind.io in Salesforce (Northwind) is connected. You can go back to Atlas."
    assert said in page.text
    exchange, userinfo, organization = fake_salesforce.requests
    assert str(exchange.url) == "https://login.salesforce.com/services/oauth2/token"
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "code_verifier": exchange.form["code_verifier"],
        "redirect_uri": "http://testserver/oauth/callback",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    assert str(userinfo.url) == "https://login.salesforce.com/services/oauth2/userinfo"
    assert userinfo.headers["authorization"] == f"Bearer {ACCESS_1}"
    assert (organization.url.host, organization.url.path) == (
        "northwind.my.salesforce.com",
        "/services/data/v67.0/query",
    )
    assert organization.url.params["q"] == "SELECT Name FROM Organization"
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "salesforce",
        "address": "maya@northwind.io",
        "name": "Maya Chen",
        "state": "connected",
        "products": [],
        "problem": None,
        "workspace": None,
        "crm_account": {"id": NORTHWIND.id, "name": "Northwind"},
        "settings": {},
        "notice": None,
        "connected_by": None,
    }
    with closing(connect()) as database:
        [stored] = list_connections(database)
    assert stored.crm == CrmAccount(
        NORTHWIND.id, "Northwind", "https://northwind.my.salesforce.com", MAYA.id
    )
    tokens = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (tokens["access_token"], tokens["refresh_token"]) == (ACCESS_1, "salesforce-refresh-1")
    # Salesforce says no expiry; a session lasts two hours unless the org says otherwise.
    assert tokens["expires_at"] == NOW + 2 * 60 * 60
    assert tokens["scopes"] == ["api", "refresh_token", "id"]


def test_the_same_salesforce_user_connecting_again_updates_its_one_connection(
    rpc: Rpc, browser: TestClient, fake_salesforce: FakeSalesforce
) -> None:
    connect_salesforce(rpc, browser, fake_salesforce, MAYA)
    [first] = rpc.call("connection.list")["connections"]

    connect_salesforce(rpc, browser, fake_salesforce, SalesforceUser(MAYA.id, MAYA.email, "Maya"))

    [again] = rpc.call("connection.list")["connections"]
    assert (again["id"], again["name"]) == (first["id"], "Maya")


@pytest.mark.parametrize(
    ("code", "said"),
    [
        (
            "API_DISABLED_FOR_ORG",
            "Your Salesforce plan doesn't let apps connect. Upload a CSV export instead.",
        ),
        (
            "API_CURRENTLY_DISABLED",
            "Your Salesforce user isn't allowed to use apps. Ask your Salesforce admin to turn on"
            " API Enabled for you, then connect again.",
        ),
    ],
)
def test_an_org_without_api_access_is_refused_with_words_that_say_what_to_do_instead(
    rpc: Rpc, browser: TestClient, fake_salesforce: FakeSalesforce, code: str, said: str
) -> None:
    fake_salesforce.disable_api(code)

    page = connect_salesforce(rpc, browser, fake_salesforce, MAYA)

    assert said in page
    listed = rpc.call("connection.list")
    assert listed["connections"] == []
    assert listed["sign_in_problem"] == {"provider": "salesforce", "text": said, "admin_link": None}


def test_removing_salesforce_signs_atlas_out_at_salesforce_then_forgets_it(
    rpc: Rpc, browser: TestClient, fake_salesforce: FakeSalesforce, isolated_home: Path
) -> None:
    connect_salesforce(rpc, browser, fake_salesforce, MAYA)
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_salesforce.revoked == ["salesforce-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()
