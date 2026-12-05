"""A Self-hosted Atlas connecting Google through the user's own app: the Connectors list offering
it, saving and removing it, and a sign-in through it coming back to the engine on localhost."""

import json
import stat
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.api import auth
from atlas.api.app import create_app
from atlas.integrations.providers import Providers, providers_from_config
from tests.api.rep_client import REP_TOKEN, browser_beside
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.key_file import hold_clients

# Where a Self-hosted Atlas answers on the user's own computer, as its installer starts it.
SOCKET = "ws://127.0.0.1:8700/ws"
RETURN_ADDRESS = "http://localhost:8700/oauth/callback"
CLIENT_ID = "1234-own.apps.googleusercontent.com"
CLIENT_SECRET = "GOCSPX-own-secret"


def _own_app_http(fake_google: FakeGoogle) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=fake_google)


@pytest.fixture
def engine(fake_openai: FakeOpenAI, fake_google: FakeGoogle) -> Iterator[TestClient]:
    """An engine with no client of Esoteria's, reached at its own address on this computer; an own
    app's requests reach the fake Google."""
    providers = Providers(own_app_http=lambda: _own_app_http(fake_google))
    with _client(create_app(openai=fake_openai.client(), providers=providers)) as client:
        yield client


def _client(app: Any) -> TestClient:
    auth.save_token(REP_TOKEN)
    return TestClient(app, headers={"Authorization": f"Bearer {REP_TOKEN}"})


@pytest.fixture
def rpc(engine: TestClient) -> Iterator[Rpc]:
    with engine.websocket_connect(SOCKET) as socket:
        yield Rpc(socket)


def _google(rpc: Rpc) -> dict[str, Any]:
    connectors = rpc.call("connector.list")["connectors"]
    return next(c for c in connectors if c["id"] == "google")


def _save(rpc: Rpc, provider: str = "google", **values: str) -> dict[str, Any]:
    return rpc.call(
        "connector.own_app.save",
        {
            "provider": provider,
            "client_id": values.get("client_id", CLIENT_ID),
            "client_secret": values.get("client_secret", CLIENT_SECRET),
        },
    )


def test_an_engine_with_no_google_client_offers_googles_own_app_with_its_return_address(
    rpc: Rpc,
) -> None:
    google = _google(rpc)

    assert google["offered"] is False
    own = google["own_app"]
    assert own["return_address"] == RETURN_ADDRESS
    assert own["client_id"] is None
    assert own["console"].startswith("https://console.cloud.google.com/")
    assert own["steps"] and all(isinstance(step, str) and step for step in own["steps"])
    assert own["kind"] == "client"


def test_a_connector_with_esoterias_client_offers_no_own_app(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "google")
    app = create_app(openai=fake_openai.client(), providers=providers_from_config())
    with _client(app) as client, client.websocket_connect(SOCKET) as socket:
        connectors = Rpc(socket).call("connector.list")["connectors"]

    google = next(c for c in connectors if c["id"] == "google")
    assert (google["offered"], google["own_app"]) == (True, None)
    microsoft = next(c for c in connectors if c["id"] == "microsoft")
    assert microsoft["own_app"] is not None


def test_slack_with_esoterias_client_offers_no_manifest_and_takes_no_pasted_token(
    fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "slack")
    app = create_app(openai=fake_openai.client(), providers=providers_from_config())
    with _client(app) as client, client.websocket_connect(SOCKET) as socket:
        rpc = Rpc(socket)
        slack = next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "slack")
        with pytest.raises(RpcError) as refused:
            rpc.call("connector.own_app.connect", {"provider": "slack", "token": "xoxp-1-own"})

    assert (slack["offered"], slack["own_app"]) == (True, None)
    assert "Slack" in refused.value.message


def test_a_connector_with_no_own_app_steps_offers_none(rpc: Rpc) -> None:
    connectors = rpc.call("connector.list")["connectors"]

    github = next(c for c in connectors if c["id"] == "github")
    assert github.get("own_app") is None
    with pytest.raises(RpcError) as refused:
        _save(rpc, "github")
    assert "GitHub" in refused.value.message


def test_saving_an_own_app_offers_google_with_its_client_id_and_never_its_secret(
    rpc: Rpc,
) -> None:
    _save(rpc)

    google = _google(rpc)
    assert google["offered"] is True
    assert google["own_app"]["client_id"] == CLIENT_ID
    listed = json.dumps(rpc.call("connector.list")) + json.dumps(rpc.call("connection.list"))
    assert CLIENT_SECRET not in listed
    assert "google" in rpc.call("connection.list")["providers"]


def test_the_secret_is_kept_readable_by_the_profiles_user_alone(rpc: Rpc) -> None:
    _save(rpc)

    kept = [path for path in paths.credentials_dir().iterdir() if CLIENT_SECRET in _text(path)]
    assert len(kept) == 1
    assert stat.S_IMODE(kept[0].stat().st_mode) == 0o600


def _text(path: Path) -> str:
    return path.read_text() if path.is_file() else ""


def test_an_own_app_with_an_empty_client_id_or_secret_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError):
        _save(rpc, client_id="  ")
    with pytest.raises(RpcError):
        _save(rpc, client_secret="")

    assert _google(rpc)["own_app"]["client_id"] is None


def test_connect_opens_googles_page_with_the_own_app_and_the_localhost_return(rpc: Rpc) -> None:
    _save(rpc)

    url: str = rpc.call("connection.start", {"provider": "google"})["url"]

    query = dict(parse_qsl(urlsplit(url).query))
    assert urlsplit(url).netloc == "accounts.google.com"
    assert (query["client_id"], query["redirect_uri"]) == (CLIENT_ID, RETURN_ADDRESS)


def test_coming_back_through_the_own_app_connects_the_account(
    engine: TestClient, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _save(rpc)
    fake_google.accept_code("code-1", "priya@acme.com", name="Priya Rao")
    url: str = rpc.call("connection.start", {"provider": "google"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]

    with browser_beside(engine) as browser:
        page = browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    assert page.status_code == 200 and "Connected" in page.text
    exchange = next(r for r in fake_google.requests if r.url.path == "/token")
    assert (exchange.form["client_id"], exchange.form["client_secret"]) == (
        CLIENT_ID,
        CLIENT_SECRET,
    )
    assert exchange.form["redirect_uri"] == RETURN_ADDRESS
    [connection] = rpc.call("connection.list")["connections"]
    assert (connection["provider"], connection["address"]) == ("google", "priya@acme.com")


def test_the_own_app_cant_be_changed_or_removed_while_an_account_is_connected_through_it(
    engine: TestClient, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    _save(rpc)
    fake_google.accept_code("code-1", "priya@acme.com")
    url: str = rpc.call("connection.start", {"provider": "google"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    with browser_beside(engine) as browser:
        browser.get("/oauth/callback", params={"code": "code-1", "state": state})

    with pytest.raises(RpcError) as replaced:
        _save(rpc, client_id="another.apps.googleusercontent.com")
    with pytest.raises(RpcError) as removed:
        rpc.call("connector.own_app.remove", {"provider": "google"})

    assert "Disconnect" in replaced.value.message and "Disconnect" in removed.value.message
    assert _google(rpc)["own_app"]["client_id"] == CLIENT_ID


def test_removing_the_own_app_takes_google_off_until_another_is_saved(rpc: Rpc) -> None:
    _save(rpc)

    rpc.call("connector.own_app.remove", {"provider": "google"})

    google = _google(rpc)
    assert (google["offered"], google["own_app"]["client_id"]) == (False, None)
    with pytest.raises(RpcError):
        rpc.call("connection.start", {"provider": "google"})
    assert not any(CLIENT_SECRET in _text(p) for p in paths.credentials_dir().iterdir())


def test_saving_again_replaces_the_own_app(rpc: Rpc) -> None:
    _save(rpc)

    _save(rpc, client_id="another.apps.googleusercontent.com", client_secret="another-secret")

    url: str = rpc.call("connection.start", {"provider": "google"})["url"]
    assert dict(parse_qsl(urlsplit(url).query))["client_id"] == "another.apps.googleusercontent.com"


def test_a_saved_own_app_is_set_up_when_the_engine_starts_again(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    _save(rpc)

    app = create_app(openai=fake_openai.client(), providers=Providers())
    with _client(app) as client, client.websocket_connect(SOCKET) as socket:
        again = Rpc(socket)
        google = next(c for c in again.call("connector.list")["connectors"] if c["id"] == "google")
        url: str = again.call("connection.start", {"provider": "google"})["url"]

    assert (google["offered"], google["own_app"]["client_id"]) == (True, CLIENT_ID)
    assert dict(parse_qsl(urlsplit(url).query))["client_id"] == CLIENT_ID
