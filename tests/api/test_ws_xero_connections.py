"""Connecting Xero: any Xero user with access to an organisation signs in to Xero Identity with
Esoteria's Xero app (OAuth 2.0 with PKCE, the code exchanged with Esoteria's client by HTTP Basic,
granular scopes for only what Atlas's catalogue reads and changes, `offline_access` and OpenID's),
and allows Atlas into one organisation on Xero's page. The connection is that organisation (its
tenant id, from Xero's connections that sign-in made) and who signed in. One sign-in connects one
organisation: allowing several at once connects none and says to pick one, so each organisation
is its own connection with its own sign-in. Without Esoteria's app in the key file Xero isn't
offered; it is on unless the profile switches it off."""

import base64
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import query, run_tool, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_xero import (
    API_HOST,
    AUTHORIZE_URL,
    CLIENT_ID,
    CLIENT_SECRET,
    TOKEN_LIFE,
    FakeXero,
    Organisation,
    XeroUser,
)

ACME = Organisation("b1a2c3d4-0000-4000-8000-00000000acme", "Acme Ltd", currency="NZD")
ACME_AU = Organisation("b1a2c3d4-0000-4000-8000-0000000acmau", "Acme Pty", currency="AUD")
MAYA = XeroUser("xero-maya", "Maya@Acme.com", "Maya", "Patel")
RETURN = "http://testserver/oauth/callback"
SCOPES = (
    "offline_access openid profile email accounting.settings.read accounting.contacts"
    " accounting.invoices accounting.payments.read accounting.reports.profitandloss.read"
    " accounting.reports.aged.read"
)


def xero(rpc: Rpc) -> dict[str, object]:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "xero")


def connect(rpc: Rpc, browser: TestClient, fake: FakeXero, *organisations: Organisation) -> str:
    """Maya signs in to Xero and allows Atlas into `organisations` (Acme's by default): the page
    the browser comes back to."""
    url = rpc.call("connection.start", {"provider": "xero"})["url"]
    returned = fake.returned(url, MAYA, *(organisations or (ACME,)))
    return browser.get("/oauth/callback", params=returned).text


@pytest.fixture(autouse=True)
def acme(fake_xero: FakeXero) -> FakeXero:
    fake_xero.add_organisation(ACME)
    fake_xero.add_organisation(ACME_AU)
    fake_xero.add_user(MAYA, ACME.tenant_id, ACME_AU.tenant_id)
    return fake_xero


def test_xero_is_off_once_the_profile_switches_it_off(rpc: Rpc) -> None:
    switch_finance(xero=False)

    ids = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "xero"})

    assert "xero" not in ids
    assert "Xero isn't switched on for this Atlas." in str(refused.value)


def test_xero_sits_on_the_finance_shelf_and_anyone_in_the_organisation_connects_it(
    rpc: Rpc,
) -> None:
    listed = xero(rpc)

    assert listed == {
        "id": "xero",
        "name": "Xero",
        "what": "Contacts, invoices, payments and reports",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "admin_invite": False,
        "reads": "your organisation's contacts, invoices, payments and reports",
        "may_draft": "Contacts and invoices made, and invoices emailed; each only on your yes",
        "connections": [],
        "own_app": None,
        "why": None,
    }
    assert "xero" in rpc.call("connection.list")["providers"]


def test_signing_in_connects_the_organisation_picked_on_xeros_page(
    rpc: Rpc, browser: TestClient, acme: FakeXero, isolated_home: Path
) -> None:
    url: str = rpc.call("connection.start", {"provider": "xero"})["url"]
    page = browser.get("/oauth/callback", params=acme.returned(url, MAYA, ACME)).text

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    asked = query(url)
    assert asked == {
        "client_id": CLIENT_ID,
        "redirect_uri": RETURN,
        "response_type": "code",
        "scope": SCOPES,
        "state": asked["state"],
        "code_challenge": asked["code_challenge"],
        "code_challenge_method": "S256",
    }
    exchange, who, tenants = acme.requests
    assert (exchange.host, exchange.path) == ("identity.xero.com", "/connect/token")
    assert exchange.body is not None and exchange.body.keys() == {
        "grant_type", "code", "redirect_uri", "code_verifier"
    }  # fmt: skip
    assert (who.host, who.path) == ("identity.xero.com", "/connect/userinfo")
    assert (tenants.method, tenants.host, tenants.path) == ("GET", API_HOST, "/connections")
    assert "maya@acme.com in Xero (Acme Ltd) is connected. You can go back to Atlas." in page
    [connection] = xero(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["address"], connection["name"], connection["crm_account"]) == (
        "maya@acme.com",
        "Maya Patel",
        {"id": ACME.tenant_id, "name": "Acme Ltd"},
    )
    assert not _files_holding(isolated_home, exchange.body["code_verifier"].encode())
    assert not _files_holding(isolated_home, who.token.encode(), outside="credentials")
    secret = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode())
    assert not _files_holding(isolated_home, secret)


def test_allowing_several_organisations_at_once_connects_none_and_asks_to_pick_one(
    rpc: Rpc, browser: TestClient, acme: FakeXero
) -> None:
    page = connect(rpc, browser, acme, ACME, ACME_AU)

    assert "Not connected" in page
    assert (
        "You allowed Atlas into 2 Xero organisations at once (Acme Ltd, Acme Pty), and Atlas"
        " connects one at a time. Connect again and pick one organisation on Xero's page; connect"
        " again for each other one."
    ) in page
    assert xero(rpc)["connections"] == []
    assert acme.connections(MAYA) == []


def test_each_organisation_connected_on_its_own_is_its_own_connection_reached_by_its_tenant(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, acme: FakeXero
) -> None:
    connect(rpc, browser, acme, ACME)
    connect(rpc, browser, acme, ACME_AU)

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "xero", "action": "organisation"}
    )

    connections = xero(rpc)["connections"]
    assert [c["crm_account"] for c in connections] == [  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
        {"id": ACME.tenant_id, "name": "Acme Ltd"},
        {"id": ACME_AU.tenant_id, "name": "Acme Pty"},
    ]
    assert [(a["account"], a["response"]["Name"]) for a in result["accounts"]] == [
        ("maya@acme.com (Xero, Acme Ltd)", "Acme Ltd"),
        ("maya@acme.com (Xero, Acme Pty)", "Acme Pty"),
    ]
    assert [r.tenant for r in acme.reads] == [ACME.tenant_id, ACME_AU.tenant_id]


def test_connecting_the_same_organisation_again_is_one_connection(
    rpc: Rpc, browser: TestClient, acme: FakeXero
) -> None:
    connect(rpc, browser, acme)
    connect(rpc, browser, acme)

    assert len(xero(rpc)["connections"]) == 1  # pyright: ignore[reportArgumentType] - the tile is untyped JSON


@pytest.mark.parametrize("fake_xero", [False], indirect=True)
def test_without_esoterias_xero_app_xero_is_listed_but_not_offered(rpc: Rpc) -> None:
    listed = xero(rpc)
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "xero"})

    assert listed["offered"] is False
    assert "xero" not in rpc.call("connection.list")["providers"]
    assert "Xero isn't set up on this Atlas server yet." in str(refused.value)


def test_half_an_hour_on_is_refreshed_and_xeros_new_refresh_token_kept(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, acme: FakeXero, clock: MovableClock
) -> None:
    connect(rpc, browser, acme)
    clock.now += TOKEN_LIFE
    run_tool(fake_openai, rpc, "RunFinanceRead", {"app": "xero", "action": "organisation"})
    clock.now += TOKEN_LIFE

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "xero", "action": "organisation"}
    )

    assert "error" not in result
    first, second = acme.refreshes
    assert first.body and first.body["refresh_token"] == "xero-refresh-4"
    assert second.body and second.body["refresh_token"] != "xero-refresh-4"


def test_an_organisation_disconnected_in_xero_asks_the_rep_to_reconnect(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, acme: FakeXero
) -> None:
    connect(rpc, browser, acme)
    acme.disconnect(ACME.tenant_id)

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "xero", "action": "organisation"}
    )

    assert "needs reconnecting" in result["problems"][0]["problem"]
    [connection] = xero(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert connection["state"] == "needs_reconnect"


def test_removing_one_organisation_revokes_its_sign_in_and_leaves_the_other(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, acme: FakeXero, isolated_home: Path
) -> None:
    connect(rpc, browser, acme, ACME)
    connect(rpc, browser, acme, ACME_AU)
    first = xero(rpc)["connections"][0]  # pyright: ignore[reportUnknownVariableType, reportIndexIssue] - the tile is untyped JSON

    rpc.call("connection.remove", {"connection_id": first["id"]})
    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "xero", "action": "organisation"}
    )

    [revoke] = [r for r in acme.requests if r.path == "/connect/revocation"]
    assert revoke.body == {"token": "xero-refresh-4"}
    assert acme.connections(MAYA) == [ACME_AU.tenant_id]
    assert [a["response"]["Name"] for a in result["accounts"]] == ["Acme Pty"]
    assert not _files_holding(isolated_home, b"xero-refresh-4")


def _files_holding(home: Path, secret: bytes, outside: str | None = None) -> list[Path]:
    return [
        path
        for path in home.rglob("*")
        if path.is_file()
        and secret in path.read_bytes()
        and (outside is None or outside not in path.parts)
    ]
