"""Connecting QuickBooks Online: a QuickBooks admin (the rep, or their admin through Send to your
admin) signs in to Intuit with Esoteria's Intuit app (OAuth 2.0, the code exchanged with Esoteria's
client by HTTP Basic, the accounting scope and OpenID's, never QuickBooks Payments'), and picks the
company, whose realmId comes back beside the code. The connection is that company and who signed
in, as OpenID's userinfo names them; its API is production's, or Intuit's sandbox on a profile set
to it. Without Esoteria's app in the key file QuickBooks isn't offered; it is off until the profile
switches it on."""

from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.finance_chat import query, run_tool, switch_finance
from tests.api.rpc import Rpc, RpcError
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_quickbooks import (
    API_HOST,
    AUTHORIZE_URL,
    CLIENT_ID,
    SANDBOX_API_HOST,
    TOKEN_LIFE,
    Company,
    FakeQuickBooks,
    IntuitUser,
)

ACME = Company("9130350000000001", "Acme Ltd")
MAYA = IntuitUser("intuit-maya", "Maya@Acme.com", "Maya", "Patel")
DEV = IntuitUser("intuit-dev", "dev@acme.com", "Dev", "Rao")
RETURN = "http://testserver/oauth/callback"


def quickbooks(rpc: Rpc) -> dict[str, object]:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "quickbooks")


def connect(rpc: Rpc, browser: TestClient, fake: FakeQuickBooks, user: IntuitUser = MAYA) -> str:
    """`user` signs in to Intuit and picks Acme: the page the browser comes back to."""
    url = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    return browser.get("/oauth/callback", params=fake.returned(url, user, ACME)).text


@pytest.fixture(autouse=True)
def acme(fake_quickbooks: FakeQuickBooks) -> FakeQuickBooks:
    switch_finance(quickbooks=True)
    fake_quickbooks.add_company(ACME)
    fake_quickbooks.add_user(MAYA, admin_of=ACME.realm)
    fake_quickbooks.add_user(DEV, admin_of=ACME.realm)
    return fake_quickbooks


def test_quickbooks_is_off_until_the_profile_switches_it_on(rpc: Rpc) -> None:
    switch_finance(quickbooks=False)

    ids = [c["id"] for c in rpc.call("connector.list")["connectors"]]
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "quickbooks"})

    assert "quickbooks" not in ids
    assert "QuickBooks isn't switched on for this Atlas." in str(refused.value)


def test_quickbooks_sits_on_the_finance_shelf_with_send_to_your_admin(rpc: Rpc) -> None:
    listed = quickbooks(rpc)

    assert listed == {
        "id": "quickbooks",
        "name": "QuickBooks",
        "what": "Customers, invoices, payments and reports",
        "shelf": "finance",
        "connects_by": "sign_in",
        "key_help": None,
        "settings": [],
        "offered": True,
        "admin_invite": True,
        "reads": "your company's customers, invoices, payments, items and reports",
        "may_draft": "Customers and invoices made, and invoices emailed; each only on your yes",
        "connections": [],
        "own_app": None,
        "why": None,
    }
    assert "quickbooks" in rpc.call("connection.list")["providers"]


def test_an_admin_signing_in_connects_the_company_they_picked(
    rpc: Rpc, browser: TestClient, acme: FakeQuickBooks, isolated_home: Path
) -> None:
    url: str = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    page = browser.get("/oauth/callback", params=acme.returned(url, MAYA, ACME)).text

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}{parts.path}" == AUTHORIZE_URL
    assert query(url) == {
        "client_id": CLIENT_ID,
        "response_type": "code",
        "scope": "com.intuit.quickbooks.accounting openid email profile",
        "redirect_uri": RETURN,
        "state": query(url)["state"],
    }
    exchange, who, company = acme.requests
    assert (exchange.host, exchange.path, exchange.body) == (
        "oauth.platform.intuit.com",
        "/oauth2/v1/tokens/bearer",
        {"grant_type": "authorization_code", "code": "intuit-code-1", "redirect_uri": RETURN},
    )
    assert (who.host, who.path, who.token) == (
        "accounts.platform.intuit.com",
        "/v1/openid_connect/userinfo",
        "intuit-access-2",
    )
    assert (company.host, company.path, company.query) == (
        API_HOST,
        f"/companyinfo/{ACME.realm}",
        {"minorversion": "75"},
    )
    assert "maya@acme.com in QuickBooks (Acme Ltd) is connected. You can go back to Atlas." in page
    [connection] = quickbooks(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["address"], connection["name"], connection["crm_account"]) == (
        "maya@acme.com",
        "Maya Patel",
        {"id": ACME.realm, "name": "Acme Ltd"},
    )
    assert not _files_holding(isolated_home, b"intuit-access-2", outside="credentials")


def test_two_admins_of_one_company_are_two_connections(
    rpc: Rpc, browser: TestClient, acme: FakeQuickBooks
) -> None:
    connect(rpc, browser, acme)
    connect(rpc, browser, acme, DEV)

    connections = quickbooks(rpc)["connections"]
    assert [c["address"] for c in connections] == ["maya@acme.com", "dev@acme.com"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON


def test_a_quickbooks_admin_connects_it_for_the_rep_through_the_admin_link(
    rpc: Rpc, browser: TestClient, acme: FakeQuickBooks
) -> None:
    sent = rpc.call("connection.invite", {"provider": "quickbooks"})
    opened = browser.get(urlsplit(str(sent["url"])).path, follow_redirects=False)
    consent = opened.headers["location"]
    page = browser.get("/oauth/callback", params=acme.returned(consent, MAYA, ACME)).text

    assert query(consent)["client_id"] == CLIENT_ID
    assert "is connected to your colleague's Atlas" in page
    [connection] = quickbooks(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert (connection["address"], connection["connected_by"]) == (
        "maya@acme.com",
        "maya@acme.com",
    )


def test_someone_who_isnt_a_quickbooks_admin_is_not_connected(
    rpc: Rpc, browser: TestClient, fake_quickbooks: FakeQuickBooks
) -> None:
    clerk = IntuitUser("intuit-clerk", "clerk@acme.com", "Sam", "Lee")
    fake_quickbooks.add_user(clerk)

    page = connect(rpc, browser, fake_quickbooks, clerk)

    assert "Not connected" in page
    assert quickbooks(rpc)["connections"] == []


def test_one_admin_connecting_the_same_company_again_is_one_connection(
    rpc: Rpc, browser: TestClient, acme: FakeQuickBooks
) -> None:
    connect(rpc, browser, acme)
    connect(rpc, browser, acme)

    assert len(quickbooks(rpc)["connections"]) == 1  # pyright: ignore[reportArgumentType] - the tile is untyped JSON


def test_a_sandbox_profile_reaches_intuits_sandbox_company(
    rpc: Rpc, browser: TestClient, fake_quickbooks: FakeQuickBooks
) -> None:
    sandbox = Company("4620816365000000001", "Sandbox Company_US_1", sandbox=True)
    fake_quickbooks.add_company(sandbox)
    fake_quickbooks.add_user(MAYA, admin_of=sandbox.realm)
    paths.config_file().write_text(
        "finance:\n  providers:\n    quickbooks: on\n  quickbooks:\n    sandbox: on\n"
    )

    url = rpc.call("connection.start", {"provider": "quickbooks"})["url"]
    page = browser.get("/oauth/callback", params=fake_quickbooks.returned(url, MAYA, sandbox)).text

    assert "maya@acme.com in QuickBooks (Sandbox Company_US_1) is connected." in page
    who, company = fake_quickbooks.requests[1:]
    assert who.host == "sandbox-accounts.platform.intuit.com"
    assert company.host == SANDBOX_API_HOST


@pytest.mark.parametrize("fake_quickbooks", [False], indirect=True)
def test_without_esoterias_intuit_app_quickbooks_is_listed_but_not_offered(rpc: Rpc) -> None:
    listed = quickbooks(rpc)
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "quickbooks"})

    assert (listed["offered"], listed["admin_invite"]) == (False, False)
    assert "quickbooks" not in rpc.call("connection.list")["providers"]
    assert "QuickBooks isn't set up on this Atlas server yet." in str(refused.value)


def test_an_hour_on_is_refreshed_and_intuits_new_refresh_token_kept(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    acme: FakeQuickBooks,
    clock: MovableClock,
) -> None:
    connect(rpc, browser, acme)
    clock.now += TOKEN_LIFE
    run_tool(fake_openai, rpc, "RunFinanceRead", {"app": "quickbooks", "action": "company"})
    clock.now += TOKEN_LIFE

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "quickbooks", "action": "company"}
    )

    assert "error" not in result
    first, second = acme.refreshes
    assert first.body and first.body["refresh_token"] == "intuit-refresh-2"
    assert second.body and second.body["refresh_token"] == "intuit-refresh-3"


def test_an_app_disconnected_in_quickbooks_asks_the_rep_to_reconnect(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    acme: FakeQuickBooks,
    clock: MovableClock,
) -> None:
    connect(rpc, browser, acme)
    acme.disconnect(ACME.realm)
    clock.now += TOKEN_LIFE

    result, _ = run_tool(
        fake_openai, rpc, "RunFinanceRead", {"app": "quickbooks", "action": "company"}
    )

    assert "needs reconnecting" in result["problems"][0]["problem"]
    [connection] = quickbooks(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON
    assert connection["state"] == "needs_reconnect"


def test_removing_quickbooks_revokes_atlas_at_intuit(
    rpc: Rpc, browser: TestClient, acme: FakeQuickBooks, isolated_home: Path
) -> None:
    connect(rpc, browser, acme)
    [connection] = quickbooks(rpc)["connections"]  # pyright: ignore[reportUnknownVariableType, reportGeneralTypeIssues] - the tile is untyped JSON

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    [revoke] = [r for r in acme.requests if r.host == "developer.api.intuit.com"]
    assert (revoke.path, revoke.body) == ("/v2/oauth2/tokens/revoke", {"token": "intuit-refresh-2"})
    assert quickbooks(rpc)["connections"] == []
    assert not _files_holding(isolated_home, b"intuit-refresh-2")


def _files_holding(home: Path, secret: bytes, outside: str | None = None) -> list[Path]:
    return [
        path
        for path in home.rglob("*")
        if path.is_file()
        and secret in path.read_bytes()
        and (outside is None or outside not in path.parts)
    ]
