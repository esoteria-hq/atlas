"""A downloaded Atlas connecting Slack through Esoteria's desktop app built into it: Connect alone
on the Connectors list; Slack's page with the built-in client, PKCE and Atlas's user scopes,
returning to Esoteria's https page, which sends the browser on to the engine's port the state
carries; the exchange by the client ID and PKCE's verifier with no secret; a token that never
expires, whose tools work; the user's own token taking over a workspace and Connect staying once
it is removed; Esoteria's hosted client winning over the built-in one; and a sign-in the app
relays from another computer sent on to the relay's port."""

import re
from collections.abc import Generator, Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from atlas.api.app import create_app
from atlas.integrations.providers import Providers, providers_from_config
from atlas.integrations.slack import SLACK_SCOPES
from atlas.integrations.tokens import read_private
from tests.api.rep_client import browser_beside, rep_client
from tests.api.rpc import Rpc
from tests.api.slack_cards import ESOTERIA, ROWAN, TEAM
from tests.api.slack_chat import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import DESKTOP_CLIENT_ID, FakeSlack
from tests.fakes.key_file import hold_clients

type Json = dict[str, Any]

SOCKET = "ws://127.0.0.1:8700/ws"
BOUNCE = "https://atlas.esoteria.ai/slack/return"
STATE = re.compile(r"v1\.[a-z][a-z0-9-]*\.[0-9a-f]{64}\.8700")


@pytest.fixture
def built_in(monkeypatch: pytest.MonkeyPatch) -> None:
    """The Mac download's key file: Esoteria's desktop app with Slack."""
    monkeypatch.setenv("SLACK_DESKTOP_CLIENT_ID", DESKTOP_CLIENT_ID)


@contextmanager
def _engine(
    fake_openai: FakeOpenAI, providers: Providers, clock: MovableClock | None = None
) -> Generator[tuple[TestClient, Rpc]]:
    clocked: dict[str, Any] = {"clock": clock} if clock else {}
    app = create_app(
        openai=fake_openai.client(),
        providers=providers,
        run_briefs=False,
        restart_within=0,
        **clocked,
    )
    with rep_client(app) as client, client.websocket_connect(SOCKET) as socket:
        yield client, Rpc(socket)


@pytest.fixture
def providers(fake_slack: FakeSlack) -> Providers:
    return Providers(own_app_http=lambda: httpx.AsyncClient(transport=fake_slack))


@pytest.fixture
def engine(
    built_in: None, fake_openai: FakeOpenAI, providers: Providers, clock: MovableClock
) -> Iterator[tuple[TestClient, Rpc]]:
    with _engine(fake_openai, providers, clock) as running:
        yield running


def _slack(rpc: Rpc) -> Json:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "slack")


def _consent(rpc: Rpc, **relayed: int) -> tuple[str, dict[str, str]]:
    url: str = rpc.call("connection.start", {"provider": "slack", **relayed})["url"]
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}{parts.path}", dict(parse_qsl(parts.query))


def _bounce(client: TestClient, code: str, state: str) -> tuple[int, str]:
    """What Esoteria's page does with Slack's return: the browser sent on to the engine's root
    with the same code and state. Its status and words."""
    with browser_beside(client) as browser:
        page = browser.get("/", params={"code": code, "state": state})
    return page.status_code, page.text


def _connect(client: TestClient, rpc: Rpc, fake_slack: FakeSlack, **rotates: bool) -> Json:
    _, consent = _consent(rpc)
    challenge = consent["code_challenge"]
    fake_slack.accept_desktop_code("code-1", ESOTERIA, ROWAN, challenge=challenge, **rotates)
    status, page = _bounce(client, "code-1", consent["state"])
    assert (status, "Connected" in page) == (200, True), page
    [connection] = rpc.call("connection.list")["connections"]
    return connection


def test_slack_with_the_built_in_app_is_offered_with_connect_and_the_own_app_tucked_away(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    slack = _slack(rpc)

    assert slack["offered"] is True
    assert (slack["own_app"]["kind"], slack["own_app"]["built_in"]) == ("token", True)


def test_connect_slack_opens_its_page_with_the_built_in_client_pkce_and_the_https_return(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    page, consent = _consent(rpc)

    assert page == "https://slack.com/oauth/v2/authorize"
    assert (consent["client_id"], consent["redirect_uri"]) == (DESKTOP_CLIENT_ID, BOUNCE)
    assert consent["user_scope"] == ",".join(SLACK_SCOPES)
    assert consent["code_challenge_method"] == "S256" and consent["code_challenge"]
    assert STATE.fullmatch(consent["state"]), consent["state"]
    assert "client_secret" not in consent


def test_the_bounce_back_connects_by_the_client_id_and_verifier_with_no_secret(
    engine: tuple[TestClient, Rpc], fake_slack: FakeSlack, isolated_home: Path
) -> None:
    client, rpc = engine

    connection = _connect(client, rpc, fake_slack)

    [exchange] = fake_slack.calls("oauth.v2.access")
    assert "authorization" not in exchange.headers
    assert "client_secret" not in exchange.form
    assert (exchange.form["client_id"], exchange.form["redirect_uri"]) == (
        DESKTOP_CLIENT_ID,
        BOUNCE,
    )
    assert exchange.form["code_verifier"]
    assert (connection["address"], connection["workspace"]["name"]) == (
        "rowan@example.com",
        "Esoteria",
    )
    stored = read_private(isolated_home / "credentials" / f"{connection['id']}.json")
    assert (stored["refresh_token"], stored["expires_at"]) == ("", None)


def test_a_state_without_the_engines_port_is_refused(
    engine: tuple[TestClient, Rpc], fake_slack: FakeSlack
) -> None:
    client, rpc = engine
    _, consent = _consent(rpc)
    fake_slack.accept_desktop_code("code-1", ESOTERIA, ROWAN, challenge=consent["code_challenge"])

    status, page = _bounce(client, "code-1", consent["state"].removesuffix(".8700"))

    assert status == 400 and "expired" in page
    assert fake_slack.calls("oauth.v2.access") == []


def test_the_built_in_connection_reads_a_month_on_without_refreshing(
    engine: tuple[TestClient, Rpc],
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    client, rpc = engine
    _connect(client, rpc, fake_slack)
    fake_slack.content(ESOTERIA).add(*TEAM)
    clock.now += timedelta(days=30)

    read = run_tool(fake_openai, rpc, "ReadSlackConversation", {"channel": "#acme-deal"})

    assert read["workspace"] == "Esoteria" and read["messages"]
    assert fake_slack.refreshes == []


def test_a_refresh_token_slack_gives_is_kept_and_refreshed_by_the_client_id_alone(
    engine: tuple[TestClient, Rpc],
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    client, rpc = engine
    _connect(client, rpc, fake_slack, rotates=True)
    fake_slack.content(ESOTERIA).add(*TEAM)
    clock.now += timedelta(hours=13)

    read = run_tool(fake_openai, rpc, "ReadSlackConversation", {"channel": "#acme-deal"})

    assert read["workspace"] == "Esoteria" and read["messages"]
    [refresh] = fake_slack.refreshes
    assert refresh.form["client_id"] == DESKTOP_CLIENT_ID
    assert "client_secret" not in refresh.form and "authorization" not in refresh.headers


def test_the_users_own_token_takes_over_the_workspace_and_connect_stays_once_it_goes(
    engine: tuple[TestClient, Rpc], fake_slack: FakeSlack, isolated_home: Path
) -> None:
    client, rpc = engine
    built = _connect(client, rpc, fake_slack)
    own_token = fake_slack.install(ESOTERIA, ROWAN)

    own = rpc.call("connector.own_app.connect", {"provider": "slack", "token": own_token})
    stored = read_private(isolated_home / "credentials" / f"{built['id']}.json")
    rpc.call("connection.remove", {"connection_id": built["id"]})
    slack = _slack(rpc)
    _, again = _consent(rpc)

    assert own["connection"]["id"] == built["id"]
    assert stored["access_token"] == own_token
    assert rpc.call("connection.list")["connections"] == []
    assert (slack["offered"], slack["own_app"]["built_in"]) == (True, True)
    assert (again["client_id"], again["redirect_uri"]) == (DESKTOP_CLIENT_ID, BOUNCE)


def test_esoterias_hosted_client_wins_over_the_built_in_one(
    built_in: None, fake_openai: FakeOpenAI, monkeypatch: pytest.MonkeyPatch
) -> None:
    hold_clients(monkeypatch, "slack")

    with _engine(fake_openai, providers_from_config()) as (_, rpc):
        slack = _slack(rpc)
        _, consent = _consent(rpc)

    assert (slack["offered"], slack["own_app"]) == (True, None)
    assert consent["client_id"] == "slack_oauth_client_id-value"
    assert consent["redirect_uri"] == "http://127.0.0.1:8700/oauth/callback"
    assert "code_challenge" not in consent
    assert re.fullmatch(r"v1\.[a-z][a-z0-9-]*\.[0-9a-f]{64}", consent["state"])


def test_with_no_built_in_app_slack_asks_for_the_users_own_token(
    fake_openai: FakeOpenAI, providers: Providers
) -> None:
    with _engine(fake_openai, providers) as (_, rpc):
        slack = _slack(rpc)

    assert slack["offered"] is False
    assert (slack["own_app"]["kind"], slack["own_app"]["built_in"]) == ("token", False)


def test_a_sign_in_the_app_relays_has_esoterias_page_send_the_browser_to_the_relays_port(
    engine: tuple[TestClient, Rpc],
) -> None:
    _, rpc = engine

    _, consent = _consent(rpc, relay_port=53123)

    assert consent["redirect_uri"] == BOUNCE
    assert re.fullmatch(r"v1\.[a-z][a-z0-9-]*\.[0-9a-f]{64}\.53123", consent["state"])
