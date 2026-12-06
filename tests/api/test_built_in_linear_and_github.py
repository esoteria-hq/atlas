"""A downloaded Atlas connecting Linear and GitHub through Esoteria's desktop apps built into it.

Linear: Connect alone on the Connectors list, Linear's page with the built-in client, PKCE and the
loopback return `http://localhost:<port>`, the return there connecting, and the exchange and every
refresh sent by the client ID alone, never a secret. Its app takes only the ports registered with
Linear, so a sign-in the app relays from another computer goes through the relay at one of them, and
at any other port is refused unsent, pointing to a pasted key.

GitHub: Esoteria's OAuth app signs in by code (the device flow): Connect answers the code the user
types on GitHub's page, and the engine asks GitHub, as often as it says, until the user has
entered it (the connection lands), the code ran out or the user said no (each said as the sign-in's
problem, with nothing connected). The token carries GitHub's OAuth scopes, so the connection lists
the user's own repositories. Esoteria's hosted GitHub App wins over it.
"""

import re
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api import auth
from atlas.api.app import create_app
from atlas.integrations.providers import Providers, providers_from_config
from atlas.native_connectors import Loopback, native_connector
from tests.api.rep_client import REP_TOKEN, browser_beside
from tests.api.rpc import Rpc, RpcError
from tests.api.test_ws_linear import Linear
from tests.fakes.fake_github import FakeGitHub
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.key_file import hold_clients
from tests.waits import until

SOCKET = "ws://127.0.0.1:8700/ws"
LINEAR_ID = "linear-desktop-client"
GITHUB_ID = "Iv-desktop-oauth-app"
LINEAR_RETURN = "http://localhost:8700"


class _Vendors(httpx.AsyncBaseTransport):
    """Linear's and GitHub's fakes behind one client, by host."""

    def __init__(self, linear: Linear, github: FakeGitHub) -> None:
        self._linear = httpx.MockTransport(linear.answer)
        self._github = github

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host.endswith("linear.app"):
            return await self._linear.handle_async_request(request)
        return await self._github.handle_async_request(request)


@pytest.fixture
def built_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Mac download's key file: Esoteria's desktop apps with Linear and GitHub."""
    monkeypatch.setenv("LINEAR_DESKTOP_CLIENT_ID", LINEAR_ID)
    monkeypatch.setenv("ATLAS_GITHUB_DESKTOP_CLIENT_ID", GITHUB_ID)


@pytest.fixture
def linear() -> Linear:
    return Linear()


@pytest.fixture
def github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def waits() -> list[float]:
    """Each wait, in seconds, the engine made between asking GitHub."""
    return []


def _providers(linear: Linear, github: FakeGitHub, waits: list[float]) -> Providers:
    vendors = _Vendors(linear, github)

    async def wait(seconds: float) -> None:
        waits.append(seconds)

    return Providers(own_app_http=lambda: httpx.AsyncClient(transport=vendors), wait=wait)


@pytest.fixture
def providers(built_in: None, linear: Linear, github: FakeGitHub, waits: list[float]) -> Providers:
    return _providers(linear, github, waits)


@contextmanager
def _engine(fake_openai: FakeOpenAI, providers: Providers) -> Generator[tuple[TestClient, Rpc]]:
    auth.save_token(REP_TOKEN)
    app = create_app(openai=fake_openai.client(), providers=providers, learn_your_voice=False)
    headers = {"Authorization": f"Bearer {REP_TOKEN}"}
    with TestClient(app, headers=headers) as client, client.websocket_connect(SOCKET) as socket:
        yield client, Rpc(socket)


@pytest.fixture
def engine(fake_openai: FakeOpenAI, providers: Providers) -> Iterator[tuple[TestClient, Rpc]]:
    with _engine(fake_openai, providers) as running:
        yield running


def _tile(rpc: Rpc, provider: str) -> dict[str, Any]:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == provider)


def _forms(linear: Linear, grant: str) -> list[dict[str, str]]:
    sent = (
        dict(parse_qsl(r.content.decode()))
        for r in linear.requests
        if r.url.path.endswith("/token")
    )
    return [form for form in sent if form.get("grant_type") == grant]


def _github_connection(rpc: Rpc) -> dict[str, Any]:
    return until(
        lambda: next(
            (c for c in rpc.call("connection.list")["connections"] if c["provider"] == "github"),
            None,
        )
    )


def _problem(rpc: Rpc) -> dict[str, Any]:
    return until(lambda: rpc.call("connection.list")["sign_in_problem"])


def test_linear_with_the_built_in_app_is_offered_with_connect_and_the_own_app_tucked_away(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    linear = _tile(rpc, "linear")

    assert (linear["connects_by"], linear["offered"]) == ("sign_in_or_key", True)
    assert (linear["own_app"]["built_in"], linear["own_app"]["client_id"]) == (True, None)


def test_connect_linear_opens_its_page_with_the_built_in_client_pkce_and_the_loopback_return(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    url: str = rpc.call("connection.start", {"provider": "linear"})["url"]
    consent = dict(parse_qsl(urlsplit(url).query))

    assert url.startswith("https://linear.app/oauth/authorize?")
    assert (consent["client_id"], consent["redirect_uri"]) == (LINEAR_ID, LINEAR_RETURN)
    assert consent["code_challenge_method"] == "S256" and consent["code_challenge"]


def test_linear_connects_and_refreshes_by_its_client_id_alone(
    engine: tuple[TestClient, Rpc], linear: Linear, providers: Providers
) -> None:
    client, rpc = engine
    url: str = rpc.call("connection.start", {"provider": "linear"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]

    with browser_beside(client) as browser:
        page = browser.get("/", params={"code": "code-1", "state": state})
    [connection] = rpc.call("connection.list")["connections"]
    provider = providers.get("linear")
    assert provider is not None and client.portal is not None
    client.portal.call(
        lambda: providers.token(provider, connection["id"], now=4_102_444_800.0, in_logs="test")
    )

    assert page.status_code == 200 and "Connected" in page.text
    assert connection["workspace"] == {"id": "org-one", "name": "Acme", "address": "acme"}
    [exchange] = _forms(linear, "authorization_code")
    [refresh] = _forms(linear, "refresh_token")
    assert (exchange["client_id"], exchange["redirect_uri"]) == (LINEAR_ID, LINEAR_RETURN)
    assert exchange["code_verifier"]
    assert refresh["client_id"] == LINEAR_ID
    assert "client_secret" not in exchange and "client_secret" not in refresh


def test_github_with_the_built_in_app_is_offered_with_connect(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    github = _tile(rpc, "github")

    assert (github["connects_by"], github["offered"]) == ("sign_in_or_key", True)


def test_connect_github_answers_the_code_to_type_on_githubs_page(
    engine: tuple[TestClient, Rpc], github: FakeGitHub
) -> None:
    _, rpc = engine
    github.device_answers = ["authorization_pending"] * 3

    started = rpc.call("connection.start", {"provider": "github"})

    assert started["url"] == "https://github.com/login/device"
    assert started["device"]["user_code"] == "WDJB-MJHT"
    assert started["device"]["expires_at"] > 0
    asked = github.device_requests[0]
    assert asked == {"client_id": GITHUB_ID, "scope": "repo read:org"}


def test_github_connects_once_the_code_is_entered_asking_as_often_as_github_says(
    engine: tuple[TestClient, Rpc], github: FakeGitHub, waits: list[float]
) -> None:
    _, rpc = engine

    rpc.call("connection.start", {"provider": "github"})
    connection = _github_connection(rpc)
    listed = rpc.call("github.repositories", {"connection_id": connection["id"]})

    assert (connection["address"], connection["state"]) == ("octocat", "connected")
    polls = github.device_requests[1:]
    assert [p["grant_type"] for p in polls] == ["urn:ietf:params:oauth:grant-type:device_code"] * 2
    assert {(p["client_id"], p["device_code"]) for p in polls} == {(GITHUB_ID, "device-code-1")}
    assert not any("client_secret" in p for p in github.device_requests)
    assert waits == [5.0, 5.0]
    assert [r["full_name"] for r in listed["repositories"]] == ["acme/private", "acme/other"]


def test_github_keeps_the_token_it_gave_when_reading_whose_it_is_fails_once(
    engine: tuple[TestClient, Rpc], github: FakeGitHub, waits: list[float]
) -> None:
    _, rpc = engine
    github.fail_next(1)

    rpc.call("connection.start", {"provider": "github"})
    connection = _github_connection(rpc)

    assert (connection["address"], connection["state"]) == ("octocat", "connected")
    token_asks = [p for p in github.device_requests if "device_code" in p]
    assert len(token_asks) == 2, "the code is never asked about again once GitHub gave a token"


def test_github_asking_to_slow_down_is_asked_less_often(
    engine: tuple[TestClient, Rpc], github: FakeGitHub, waits: list[float]
) -> None:
    _, rpc = engine
    github.device_answers = ["slow_down", "token"]

    rpc.call("connection.start", {"provider": "github"})
    _github_connection(rpc)

    assert waits == [5.0, 10.0]


@pytest.mark.parametrize(
    ("said", "words"),
    [
        (
            "expired_token",
            "Not connected: the code ran out before it was entered on GitHub. Press Connect for"
            " a new one.",
        ),
        (
            "access_denied",
            "Not connected: you said no on GitHub's page. You can connect from Atlas any time.",
        ),
    ],
)
def test_a_code_that_ran_out_or_was_refused_is_said_and_nothing_connects(
    engine: tuple[TestClient, Rpc], github: FakeGitHub, said: str, words: str
) -> None:
    _, rpc = engine
    github.device_answers = ["authorization_pending", said]

    rpc.call("connection.start", {"provider": "github"})
    problem = _problem(rpc)

    assert (problem["provider"], problem["text"]) == ("github", words)
    assert rpc.call("connection.list")["connections"] == []


def test_esoterias_hosted_github_app_wins_over_the_built_in_one(
    built_in: None, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "github")

    with _engine(fake_openai, providers_from_config()) as (_, rpc):
        started = rpc.call("connection.start", {"provider": "github"})

    assert started["url"].startswith("https://github.com/login/oauth/authorize?")
    assert started["device"] is None


def test_github_with_no_built_in_app_takes_a_key_alone(
    fake_openai: FakeOpenAI, linear: Linear, github: FakeGitHub
) -> None:
    with _engine(fake_openai, _providers(linear, github, [])) as (_, rpc):
        tile = _tile(rpc, "github")

    assert tile["connects_by"] == "key"


def test_removing_linear_signs_out_by_its_access_token_with_no_secret(
    engine: tuple[TestClient, Rpc], linear: Linear
) -> None:
    client, rpc = engine
    url: str = rpc.call("connection.start", {"provider": "linear"})["url"]
    state = dict(parse_qsl(urlsplit(url).query))["state"]
    with browser_beside(client) as browser:
        browser.get("/", params={"code": "code-1", "state": state})
    [connection] = rpc.call("connection.list")["connections"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    [revoke] = [r for r in linear.requests if r.url.path == "/oauth/revoke"]
    assert revoke.headers["authorization"] == "Bearer access"


def test_linear_relayed_at_a_port_linear_has_registered_comes_back_there_and_connects(
    engine: tuple[TestClient, Rpc], linear: Linear
) -> None:
    client, rpc = engine
    url: str = rpc.call("connection.start", {"provider": "linear", "relay_port": 8701})["url"]
    consent = dict(parse_qsl(urlsplit(url).query))

    with browser_beside(client) as browser:
        page = browser.get("/", params={"code": "code-1", "state": consent["state"]})

    assert consent["redirect_uri"] == "http://localhost:8701"
    assert page.status_code == 200 and "Connected" in page.text
    [exchange] = _forms(linear, "authorization_code")
    assert exchange["redirect_uri"] == "http://localhost:8701"
    assert [c["provider"] for c in rpc.call("connection.list")["connections"]] == ["linear"]


@pytest.mark.parametrize("relay_port", [8700, 8705])
def test_linear_relayed_at_each_end_of_its_registered_ports_is_offered(
    engine: tuple[TestClient, Rpc], relay_port: int
) -> None:
    _, rpc = engine

    url: str = rpc.call("connection.start", {"provider": "linear", "relay_port": relay_port})["url"]

    assert dict(parse_qsl(urlsplit(url).query))["redirect_uri"] == f"http://localhost:{relay_port}"


def test_the_relay_tries_the_ports_linears_app_is_offered_at() -> None:
    relay = Path(__file__).resolve().parents[2] / "desktop" / "src" / "main" / "sign-in-relay.ts"
    listed = re.search(r"REGISTERED_PORTS: readonly number\[\] = \[([\d, ]+)\]", relay.read_text())
    linear = native_connector("linear")

    assert listed is not None, "the relay's REGISTERED_PORTS should be a list of numbers"
    assert linear is not None and linear.built_in is not None
    returns = linear.built_in.returns
    assert isinstance(returns, Loopback) and returns.ports is not None
    assert sorted(int(port) for port in listed[1].split(",")) == list(returns.ports)


@pytest.mark.parametrize("relay_port", [8699, 8706, 53123])
def test_linear_relayed_at_a_port_linear_hasnt_registered_is_refused_pointing_to_a_key(
    engine: tuple[TestClient, Rpc], linear: Linear, relay_port: int
) -> None:
    _, rpc = engine

    with pytest.raises(RpcError) as refused:
        rpc.call("connection.start", {"provider": "linear", "relay_port": relay_port})

    assert refused.value.message == (
        "Linear signs in with one click only on the computer Atlas runs on. Connect it from here"
        " with Paste a key instead."
    )
    assert linear.requests == []
