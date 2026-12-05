"""A downloaded Atlas connecting Google and Microsoft through Esoteria's desktop apps built into it:
Connect alone on the Connectors list, the consent page with the built-in client and a loopback
return at the engine's root, the return there connecting, Microsoft's public client never sending
a secret, the user's own app taking over and handing back, Esoteria's hosted client winning
over both, and a sign-in the app relays from another computer coming back to the relay's port."""

from collections.abc import Generator, Iterator
from contextlib import contextmanager
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api import auth
from atlas.api.app import create_app
from atlas.integrations.providers import Providers, providers_from_config
from tests.api.rep_client import REP_TOKEN, browser_beside
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.key_file import hold_clients

SOCKET = "ws://127.0.0.1:8700/ws"
GOOGLE_ID = "1234-desktop.apps.googleusercontent.com"
GOOGLE_SECRET = "GOCSPX-desktop-secret"
MICROSOFT_ID = "00000000-desktop-0000-0000-000000000000"
GOOGLE_RETURN = "http://127.0.0.1:8700"
MICROSOFT_RETURN = "http://localhost:8700"
OWN_ID = "5678-own.apps.googleusercontent.com"
OWN_SECRET = "GOCSPX-own-secret"
# Where the app's sign-in relay listens on the user's computer, Atlas running on another.
RELAY = 53123


class _Vendors(httpx.AsyncBaseTransport):
    """Google's and Microsoft's fakes behind one client, by host."""

    def __init__(self, google: FakeGoogle, microsoft: FakeMicrosoft) -> None:
        self._google, self._microsoft = google, microsoft

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        microsoft = host.endswith(("microsoftonline.com", "microsoft.com"))
        vendor = self._microsoft if microsoft else self._google
        return await vendor.handle_async_request(request)


@pytest.fixture
def built_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Mac download's key file: Esoteria's desktop apps with Google and Microsoft."""
    monkeypatch.setenv("GOOGLE_DESKTOP_CLIENT_ID", GOOGLE_ID)
    monkeypatch.setenv("GOOGLE_DESKTOP_CLIENT_SECRET", GOOGLE_SECRET)
    monkeypatch.setenv("MS_DESKTOP_CLIENT_ID", MICROSOFT_ID)


@contextmanager
def _engine(fake_openai: FakeOpenAI, providers: Providers) -> Generator[tuple[TestClient, Rpc]]:
    auth.save_token(REP_TOKEN)
    app = create_app(openai=fake_openai.client(), providers=providers)
    headers = {"Authorization": f"Bearer {REP_TOKEN}"}
    with TestClient(app, headers=headers) as client, client.websocket_connect(SOCKET) as socket:
        yield client, Rpc(socket)


@pytest.fixture
def providers(fake_google: FakeGoogle, fake_microsoft: FakeMicrosoft) -> Providers:
    vendors = _Vendors(fake_google, fake_microsoft)
    return Providers(own_app_http=lambda: httpx.AsyncClient(transport=vendors))


@pytest.fixture
def engine(
    built_in: None, fake_openai: FakeOpenAI, providers: Providers
) -> Iterator[tuple[TestClient, Rpc]]:
    with _engine(fake_openai, providers) as running:
        yield running


def _tile(rpc: Rpc, provider: str) -> dict[str, Any]:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == provider)


def _consent(rpc: Rpc, provider: str, **relayed: int) -> dict[str, str]:
    url: str = rpc.call("connection.start", {"provider": provider, **relayed})["url"]
    return dict(parse_qsl(urlsplit(url).query))


def _come_back(client: TestClient, code: str, state: str) -> tuple[int, str]:
    """What the browser shows coming back to the engine's root: its status and words."""
    with browser_beside(client) as browser:
        page = browser.get("/", params={"code": code, "state": state})
    return page.status_code, page.text


def _token_forms(vendor: FakeGoogle | FakeMicrosoft, grant: str) -> list[dict[str, str]]:
    return [r.form for r in vendor.requests if r.form.get("grant_type") == grant]


def test_google_with_the_built_in_app_is_offered_with_connect_and_the_own_app_tucked_away(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    google = _tile(rpc, "google")

    assert google["offered"] is True
    assert (google["own_app"]["built_in"], google["own_app"]["client_id"]) == (True, None)
    assert google["own_app"]["return_address"] == "http://localhost:8700/oauth/callback"


def test_connect_google_opens_its_page_with_the_built_in_client_and_a_loopback_return(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    consent = _consent(rpc, "google")

    assert (consent["client_id"], consent["redirect_uri"]) == (GOOGLE_ID, GOOGLE_RETURN)


def test_coming_back_to_the_engines_root_connects_google_through_the_built_in_app(
    engine: tuple[TestClient, Rpc], fake_google: FakeGoogle
) -> None:
    client, rpc = engine
    fake_google.accept_code("code-1", "priya@acme.com", name="Priya Rao")
    state = _consent(rpc, "google")["state"]

    status, page = _come_back(client, "code-1", state)

    assert status == 200 and "Connected" in page
    [exchange] = _token_forms(fake_google, "authorization_code")
    assert (exchange["client_id"], exchange["client_secret"]) == (GOOGLE_ID, GOOGLE_SECRET)
    assert exchange["redirect_uri"] == GOOGLE_RETURN
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"]) == ("google", "priya@acme.com")


def test_microsoft_connects_and_refreshes_through_its_public_client_with_no_secret(
    engine: tuple[TestClient, Rpc], fake_microsoft: FakeMicrosoft, providers: Providers
) -> None:
    client, rpc = engine
    fake_microsoft.accept_code("code-1", "priya@acme.com")
    consent = _consent(rpc, "microsoft")
    assert (consent["client_id"], consent["redirect_uri"]) == (MICROSOFT_ID, MICROSOFT_RETURN)

    status, page = _come_back(client, "code-1", consent["state"])
    [connection] = rpc.call("connection.list")["connections"]
    microsoft = providers.get("microsoft")
    assert microsoft is not None and client.portal is not None
    client.portal.call(
        lambda: providers.token(
            microsoft, connection["id"], now=4_102_444_800.0, in_logs="the test's"
        )
    )

    assert status == 200 and "Connected" in page
    [exchange] = _token_forms(fake_microsoft, "authorization_code")
    [refresh] = _token_forms(fake_microsoft, "refresh_token")
    assert (exchange["client_id"], exchange["redirect_uri"]) == (MICROSOFT_ID, MICROSOFT_RETURN)
    assert refresh["client_id"] == MICROSOFT_ID
    assert "client_secret" not in exchange and "client_secret" not in refresh


def test_the_users_own_app_takes_over_from_the_built_in_one_and_removing_it_hands_back(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    rpc.call(
        "connector.own_app.save",
        {"provider": "google", "client_id": OWN_ID, "client_secret": OWN_SECRET},
    )
    own = _consent(rpc, "google")
    saved = _tile(rpc, "google")["own_app"]
    rpc.call("connector.own_app.remove", {"provider": "google"})
    again = _consent(rpc, "google")
    removed = _tile(rpc, "google")

    assert (own["client_id"], own["redirect_uri"]) == (
        OWN_ID,
        "http://localhost:8700/oauth/callback",
    )
    assert (saved["built_in"], saved["client_id"]) == (True, OWN_ID)
    assert (again["client_id"], again["redirect_uri"]) == (GOOGLE_ID, GOOGLE_RETURN)
    assert removed["offered"] is True and removed["own_app"]["client_id"] is None


def test_esoterias_hosted_client_wins_over_the_built_in_one(
    built_in: None, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "google")

    with _engine(fake_openai, providers_from_config()) as (_, rpc):
        google = _tile(rpc, "google")
        consent = _consent(rpc, "google")

    assert (google["offered"], google["own_app"]) == (True, None)
    assert consent["client_id"] == "google_oauth_client_id-value"
    assert consent["redirect_uri"] == "http://127.0.0.1:8700/oauth/callback"


def test_with_no_built_in_app_google_asks_for_the_users_own_app_first(
    fake_openai: FakeOpenAI, providers: Providers
) -> None:
    with _engine(fake_openai, providers) as (_, rpc):
        google = _tile(rpc, "google")

    assert google["offered"] is False
    assert (google["own_app"]["built_in"], google["own_app"]["client_id"]) == (False, None)


def test_the_built_in_google_app_needs_its_secret_too(
    fake_openai: FakeOpenAI, providers: Providers, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GOOGLE_DESKTOP_CLIENT_ID", GOOGLE_ID)

    with _engine(fake_openai, providers) as (_, rpc):
        google = _tile(rpc, "google")

    assert (google["offered"], google["own_app"]["built_in"]) == (False, False)


def test_the_root_with_no_sign_in_says_the_link_expired_without_asking_for_the_token(
    engine: tuple[TestClient, Rpc],
) -> None:
    client, _ = engine

    with browser_beside(client) as browser:
        page = browser.get("/")
        posted = browser.post("/")

    assert page.status_code == 400 and "expired" in page.text
    assert posted.status_code == 401


def test_a_sign_in_the_app_relays_comes_back_to_the_relays_port_and_connects(
    engine: tuple[TestClient, Rpc], fake_google: FakeGoogle
) -> None:
    client, rpc = engine
    fake_google.accept_code("code-1", "priya@acme.com", name="Priya Rao")
    consent = _consent(rpc, "google", relay_port=RELAY)

    status, page = _come_back(client, "code-1", consent["state"])

    assert consent["redirect_uri"] == f"http://127.0.0.1:{RELAY}"
    assert status == 200 and "Connected" in page
    [exchange] = _token_forms(fake_google, "authorization_code")
    assert exchange["redirect_uri"] == f"http://127.0.0.1:{RELAY}"


def test_microsoft_relayed_comes_back_to_localhost_at_the_relays_port(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    consent = _consent(rpc, "microsoft", relay_port=RELAY)

    assert consent["redirect_uri"] == f"http://localhost:{RELAY}"


def test_the_users_own_app_comes_back_to_the_engine_however_the_app_relays(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine
    rpc.call(
        "connector.own_app.save",
        {"provider": "google", "client_id": OWN_ID, "client_secret": OWN_SECRET},
    )

    consent = _consent(rpc, "google", relay_port=RELAY)

    assert consent["redirect_uri"] == "http://localhost:8700/oauth/callback"
