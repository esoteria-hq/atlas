"""Connecting a Google account: the consent page, the sign-in's return, listing and removing."""

import base64
import hashlib
import logging
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api.app import create_app
from atlas.integrations.providers import Providers
from tests.api.google_accounts import consent_query, sign_in
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.credential_files import files_holding
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import CLIENT_ID, CLIENT_SECRET, FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI

GOOGLE = "https://www.googleapis.com/auth/"
CONNECT_GOOGLE_SCOPES = [
    "openid",
    f"{GOOGLE}userinfo.email",
    f"{GOOGLE}userinfo.profile",
    f"{GOOGLE}gmail.modify",
    f"{GOOGLE}calendar",
    f"{GOOGLE}drive.file",
    f"{GOOGLE}documents",
    f"{GOOGLE}spreadsheets",
    f"{GOOGLE}presentations",
]
GOOGLE_PRODUCTS = ["Gmail", "Calendar", "Drive"]
# What Connect Google asked for before verification, which an account connected then still holds.
EARLIER_GOOGLE_SCOPES = [
    *CONNECT_GOOGLE_SCOPES,
    f"{GOOGLE}contacts",
    f"{GOOGLE}contacts.other.readonly",
    f"{GOOGLE}directory.readonly",
    f"{GOOGLE}tasks",
    f"{GOOGLE}meetings.space.readonly",
    f"{GOOGLE}forms.body",
    f"{GOOGLE}forms.responses.readonly",
]
# Google's restricted scopes, each defended in verification: Atlas asks for Gmail's alone.
RESTRICTED = {"drive", "drive.readonly", "drive.metadata", "drive.metadata.readonly"} | {
    "chat.messages",
    "chat.messages.readonly",
    "chat.readonly",
}


def test_connect_google_opens_googles_consent_page_asking_for_gmail_calendar_and_drive(
    rpc: Rpc,
) -> None:
    url: str = rpc.call("connection.start", {"provider": "google"})["url"]

    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query))
    assert (parts.scheme, parts.netloc, parts.path) == (
        "https",
        "accounts.google.com",
        "/o/oauth2/v2/auth",
    )
    assert query["client_id"] == CLIENT_ID
    assert query["redirect_uri"] == "http://testserver/oauth/callback"
    assert query["response_type"] == "code"
    assert query["scope"].split() == CONNECT_GOOGLE_SCOPES
    assert not {scope.removeprefix(GOOGLE) for scope in query["scope"].split()} & RESTRICTED
    assert (query["access_type"], query["prompt"]) == ("offline", "consent")
    assert query["code_challenge_method"] == "S256"
    assert query["state"]


def test_google_is_told_which_account_so_it_skips_its_account_chooser(rpc: Rpc) -> None:
    url: str = rpc.call("connection.start", {"provider": "google", "login_hint": "priya@acme.com"})[
        "url"
    ]

    assert dict(parse_qsl(urlsplit(url).query))["login_hint"] == "priya@acme.com"


def test_a_hint_that_isnt_an_email_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        rpc.call("connection.start", {"provider": "google", "login_hint": "x&prompt=none"})


def test_coming_back_from_google_connects_the_account(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code("code-1", "Priya@Acme.com", name="Priya Rao")
    query = consent_query(rpc)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": query["state"]})

    assert page.status_code == 200
    assert "Connected" in page.text and "priya@acme.com" in page.text
    exchange = next(r for r in fake_google.requests if r.url.path == "/token")
    verifier = exchange.form["code_verifier"]
    assert exchange.form == {
        "grant_type": "authorization_code",
        "code": "code-1",
        "code_verifier": verifier,
        "redirect_uri": "http://testserver/oauth/callback",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    assert challenge.decode().rstrip("=") == query["code_challenge"]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection == {
        "id": connection["id"],
        "provider": "google",
        "address": "priya@acme.com",
        "name": "Priya Rao",
        "state": "connected",
        "products": GOOGLE_PRODUCTS,
        "problem": None,
        "workspace": None,
        "crm_account": None,
        "settings": {},
        "notice": None,
        "connected_by": None,
        "connected_at": connection["connected_at"],
    }


def test_the_list_says_which_providers_this_server_can_connect(rpc: Rpc) -> None:
    listed = rpc.call("connection.list")
    page = [connector["id"] for connector in rpc.call("connector.list")["connectors"]]
    assert listed["providers"] == [name for name in page if name in listed["providers"]]
    assert {**listed, "providers": set(listed["providers"])} == {
        "connections": [],
        "providers": {
            "google",
            "microsoft",
            "slack",
            "hubspot",
            "salesforce",
            "pipedrive",
            "apollo",
            "attio",
            "close",
            "folk",
            "streak",
            "copper",
            "hunter",
            "prospeo",
            "rocketreach",
            "anymailfinder",
            "findymail",
            "tomba",
            "theirstack",
            "storeleads",
            "n8n",
            "activecampaign",
            "fireflies",
            *("calendly", "dropbox", "gamma", "canva", "miro", "atlassian", "asana"),
            *("monday", "clickup", "todoist", "airtable"),
            "stripe",
            "link",
            "quickbooks",
            "ramp",
            "brex",
            "mercury",
            "expensify",
            "navan",
            "xero",
        },
        "sign_in_problem": None,
    }


def test_a_server_without_a_google_client_refuses_to_connect_google(
    fake_openai: FakeOpenAI,
) -> None:
    with (
        rep_client(create_app(openai=fake_openai.client(), providers=Providers())) as client,
        client.websocket_connect("/ws") as socket,
    ):
        rpc = Rpc(socket)
        listed = rpc.call("connection.list")
        with pytest.raises(RpcError) as refused:
            rpc.call("connection.start", {"provider": "google"})

    assert listed["providers"] == []
    assert refused.value.message == "Google isn't set up on this Atlas server yet."


def test_a_link_works_once(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    state = consent_query(rpc)["state"]
    browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    again = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert again.status_code == 400
    assert "This link expired or was already used. Start again from Atlas." in again.text
    assert len(rpc.call("connection.list")["connections"]) == 1
    assert len([r for r in fake_google.requests if r.url.path == "/token"]) == 1


def test_a_return_whose_code_exchange_failed_cannot_be_used_again(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    state = consent_query(rpc)["state"]
    failed = browser.get("/oauth/callback", params={"code": "code-1", "state": state})
    fake_google.accept_code("code-1", "priya@acme.com")

    again = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert (failed.status_code, again.status_code) == (400, 400)
    assert "This link expired or was already used. Start again from Atlas." in again.text
    assert rpc.call("connection.list")["connections"] == []
    assert len([r for r in fake_google.requests if r.url.path == "/token"]) == 1


def test_a_link_from_before_the_engine_restarted_still_connects(
    fake_openai: FakeOpenAI, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    def engine() -> TestClient:
        providers = Providers(fake_google.provider())
        return rep_client(create_app(openai=fake_openai.client(), providers=providers, clock=clock))

    fake_google.accept_code("code-1", "priya@acme.com")
    with engine() as browser, browser.websocket_connect("/ws") as socket:
        state = consent_query(Rpc(socket))["state"]

    with engine() as browser, browser.websocket_connect("/ws") as socket:
        page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})
        connections = Rpc(socket).call("connection.list")["connections"]

    assert page.status_code == 200
    assert "Connected" in page.text and "priya@acme.com" in page.text
    assert len(connections) == 1
    assert len([r for r in fake_google.requests if r.url.path == "/token"]) == 1


def test_a_link_just_short_of_an_hour_old_still_connects(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    state = consent_query(rpc)["state"]
    clock.now += timedelta(minutes=60, seconds=-1)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 200
    assert len(rpc.call("connection.list")["connections"]) == 1


@pytest.mark.parametrize(
    "state", ["", "v1.rowan.abc.def", "garbage", "v1.rowan." + "a" * 64 + "." + "0" * 64]
)
def test_a_return_atlas_never_started_connects_nothing(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, state: str
) -> None:
    fake_google.accept_code("code-1", "mallory@evil.com")
    consent_query(rpc)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 400
    assert "This link expired or was already used. Start again from Atlas." in page.text
    assert rpc.call("connection.list")["connections"] == []
    assert fake_google.requests == []


def test_a_link_older_than_an_hour_has_expired(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    state = consent_query(rpc)["state"]
    clock.now += timedelta(minutes=60, seconds=1)

    page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 400
    assert rpc.call("connection.list")["connections"] == []


def test_connecting_the_same_account_again_updates_it_and_another_account_adds_one(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com", scopes=[f"{GOOGLE}gmail.modify"])
    fake_google.accept_code("code-2", "PRIYA@acme.com")
    fake_google.accept_code("code-3", "priya.rao@example.com")
    sign_in(rpc, browser, "code-1")
    [first] = rpc.call("connection.list")["connections"]

    sign_in(rpc, browser, "code-2")
    sign_in(rpc, browser, "code-3")

    connections = rpc.call("connection.list")["connections"]
    assert [(c["id"] == first["id"], c["address"]) for c in connections] == [
        (True, "priya@acme.com"),
        (False, "priya.rao@example.com"),
    ]
    assert first["products"] == ["Gmail"]
    assert connections[0]["products"] == GOOGLE_PRODUCTS


def test_drive_is_had_with_only_the_files_atlas_makes_or_is_given(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code(
        "code-1", "priya@acme.com", scopes=[f"{GOOGLE}gmail.modify", f"{GOOGLE}drive.file"]
    )

    sign_in(rpc, browser, "code-1")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Gmail", "Drive"]


def test_an_account_connected_when_atlas_read_all_of_drive_still_has_drive(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code(
        "code-1", "priya@acme.com", scopes=[f"{GOOGLE}gmail.modify", f"{GOOGLE}drive.readonly"]
    )

    sign_in(rpc, browser, "code-1")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Gmail", "Drive"]


def test_an_account_connected_with_google_chat_no_longer_lists_it(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code(
        "code-1",
        "priya@acme.com",
        scopes=[f"{GOOGLE}gmail.modify", f"{GOOGLE}chat.messages", f"{GOOGLE}chat.spaces.readonly"],
    )

    sign_in(rpc, browser, "code-1")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Gmail"]


def test_an_account_connected_with_the_old_full_drive_scope_still_has_drive(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code(
        "code-1", "priya@acme.com", scopes=[f"{GOOGLE}gmail.modify", f"{GOOGLE}drive"]
    )

    sign_in(rpc, browser, "code-1")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Gmail", "Drive"]


def test_an_account_connected_before_verification_keeps_contacts_tasks_meet_and_forms(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com", scopes=EARLIER_GOOGLE_SCOPES)

    sign_in(rpc, browser, "code-1")

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == [
        "Gmail",
        "Calendar",
        "Drive",
        "Contacts",
        "Tasks",
        "Meet",
        "Forms",
    ]


def test_removing_a_connection_signs_atlas_out_at_google_and_forgets_it(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, isolated_home: Path
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    sign_in(rpc, browser, "code-1")
    [connection] = rpc.call("connection.list")["connections"]

    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}

    assert fake_google.revoked == ["google-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []
    assert not files_holding(isolated_home, b"google-refresh-1")


def test_removing_a_connection_after_its_hour_revokes_its_refresh_token_without_refreshing(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, clock: MovableClock
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    sign_in(rpc, browser, "code-1")
    [connection] = rpc.call("connection.list")["connections"]
    clock.now += timedelta(hours=2)

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert fake_google.refreshes == 0
    assert fake_google.revoked == ["google-refresh-1"]
    assert rpc.call("connection.list")["connections"] == []


def test_a_sign_in_another_vault_key_sealed_is_kept_until_the_user_removes_it(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_google.accept_code("code-1", "priya@acme.com")
    sign_in(rpc, browser, "code-1")
    [connection] = rpc.call("connection.list")["connections"]
    tokens = paths.credentials_dir() / f"{connection['id']}.json"
    sealed = tokens.read_bytes()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())
    fake_google.accept_code("code-2", "priya@acme.com")

    page = sign_in(rpc, browser, "code-2")

    assert "Put your old Vault key back, or disconnect that app on Connectors" in page
    assert tokens.read_bytes() == sealed
    assert rpc.call("connection.remove", {"connection_id": connection["id"]}) == {}
    assert not tokens.exists()
    fake_google.accept_code("code-3", "priya@acme.com")
    sign_in(rpc, browser, "code-3")
    [connected] = rpc.call("connection.list")["connections"]
    assert connected["state"] == "connected"


def test_removing_a_connection_that_isnt_there_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("connection.remove", {"connection_id": "nope"})

    assert refused.value.message == "No connection 'nope'."


def test_tokens_live_only_in_a_file_only_the_profile_can_read(
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    isolated_home: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    fake_google.accept_code("code-1", "priya@acme.com")

    sign_in(rpc, browser, "code-1")
    listed = rpc.call("connection.list")

    holding = files_holding(isolated_home, b"google-refresh-1")
    assert [path.parent.name for path in holding] == ["credentials"]
    assert all(path.stat().st_mode & 0o777 == 0o600 for path in holding)
    assert not files_holding(isolated_home, b"google-access-1", outside="credentials")
    assert "google-access-1" not in str(listed) and "google-refresh-1" not in str(listed)
    assert "google-access-1" not in caplog.text and "google-refresh-1" not in caplog.text


def test_the_sign_in_return_needs_no_atlas_token_but_everything_else_still_does(
    client: TestClient, browser: TestClient
) -> None:
    assert browser.get("/oauth/callback").status_code == 400
    assert browser.get("/health").status_code == 401
    assert browser.post("/oauth/callback").status_code == 401


def test_behind_the_gateway_the_return_address_is_the_servers_public_one(
    client: TestClient,
) -> None:
    forwarded = {"x-forwarded-host": "atlas.esoteria.ai", "x-forwarded-proto": "https"}

    with client.websocket_connect("/ws", headers=forwarded) as socket:
        query = consent_query(Rpc(socket))

    assert query["redirect_uri"] == "https://atlas.esoteria.ai/oauth/callback"


def test_the_state_names_the_profile_the_gateway_knows(fake_openai: FakeOpenAI) -> None:
    app = create_app(
        openai=fake_openai.client(),
        providers=Providers(FakeGoogle().provider()),
        profile="rowan",
    )

    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        state = consent_query(Rpc(socket))["state"]

    assert state.startswith("v1.rowan.")
    assert len(state) == len("v1.rowan.") + 64


def test_partial_google_sign_in_exposes_blocked_products_and_clears_on_reconnect(
    rpc: Rpc, browser: TestClient, fake_google: FakeGoogle
) -> None:
    from atlas.integrations.google import PRODUCTS

    gmail_only = [scope for product, scope in PRODUCTS if product == "Gmail"]
    fake_google.accept_code("code-partial", "priya@acme.com", scopes=["openid", *gmail_only])
    query = consent_query(rpc)
    browser.get("/oauth/callback", params={"code": "code-partial", "state": query["state"]})

    [connection] = rpc.call("connection.list")["connections"]
    assert connection["products"] == ["Gmail"]
    assert connection["blocked_products"] == ["Calendar", "Drive"]

    fake_google.accept_code("code-full", "priya@acme.com")
    query2 = consent_query(rpc)
    browser.get("/oauth/callback", params={"code": "code-full", "state": query2["state"]})

    [after] = rpc.call("connection.list")["connections"]
    assert after.get("blocked_products", []) == []
    assert after["products"] == GOOGLE_PRODUCTS
