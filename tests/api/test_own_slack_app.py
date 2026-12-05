"""A Self-hosted Atlas connecting Slack through the user's own Slack app: Slack takes only https
return addresses, so the Connectors list gives a manifest to make the app from, and the User OAuth
Token the installed app shows (`xoxp-`) connects the workspace as a sign-in does; it never expires,
so it is never refreshed. Hosted Atlas offering none of it: `test_own_apps`."""

import base64
import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from atlas.api.app import create_app
from atlas.integrations.providers import Provider, Providers
from atlas.integrations.slack import SLACK_SCOPES, slack_app
from atlas.integrations.tokens import read_private
from tests.api.rep_client import rep_client
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import ESOTERIA, ROWAN, TEAM, propose
from tests.api.slack_chat import run_tool
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack, SlackMember

type Json = dict[str, Any]


@pytest.fixture
def fake_providers(
    fake_providers: dict[str, Provider], fake_slack: FakeSlack
) -> dict[str, Provider]:
    """Every fake's provider, Slack's as a Self-hosted Atlas has it: no client of Esoteria's, its
    requests reaching the fake Slack."""
    return {
        **fake_providers,
        "slack": Provider(slack_app("", ""), httpx.AsyncClient(transport=fake_slack)),
    }


def _slack(rpc: Rpc) -> Json:
    return next(c for c in rpc.call("connector.list")["connectors"] if c["id"] == "slack")


def _connect(rpc: Rpc, token: str) -> Json:
    return rpc.call("connector.own_app.connect", {"provider": "slack", "token": token})


def test_an_atlas_with_no_slack_client_gives_the_manifest_and_asks_for_the_user_token(
    rpc: Rpc,
) -> None:
    slack = _slack(rpc)

    assert slack["offered"] is False
    own = slack["own_app"]
    assert (own["kind"], own["token_name"], own["token_prefix"]) == (
        "token",
        "User OAuth Token",
        "xoxp-",
    )
    assert own["console"] == "https://api.slack.com/apps"
    assert any("From a manifest" in step for step in own["steps"])
    manifest = json.loads(own["manifest"])
    assert manifest["display_information"]["name"] == "Atlas"
    assert manifest["oauth_config"]["scopes"] == {"user": list(SLACK_SCOPES)}
    assert manifest["settings"]["token_rotation_enabled"] is False
    assert "bot_user" not in manifest.get("features", {})


def test_a_pasted_user_token_connects_the_workspace_as_slacks_sign_in_does(
    rpc: Rpc, fake_slack: FakeSlack, isolated_home: Path
) -> None:
    token = fake_slack.install(ESOTERIA, ROWAN)

    connected = _connect(rpc, f"  {token}\n")["connection"]

    [listed] = rpc.call("connection.list")["connections"]
    assert listed == connected
    assert (listed["provider"], listed["address"], listed["name"], listed["state"]) == (
        "slack",
        "rowan@example.com",
        "Rowan Holland",
        "connected",
    )
    assert listed["workspace"] == {
        "id": "T0ESO",
        "name": "Esoteria",
        "address": "esoteria.slack.com",
    }
    signed_in, profile = fake_slack.requests
    assert str(signed_in.url) == "https://slack.com/api/auth.test"
    assert signed_in.headers["authorization"] == f"Bearer {token}"
    assert (str(profile.url), profile.form) == (
        "https://slack.com/api/users.info",
        {"user": "U0ROWAN"},
    )
    stored = read_private(isolated_home / "credentials" / f"{listed['id']}.json")
    assert (stored["access_token"], stored["refresh_token"], stored["expires_at"]) == (
        token,
        "",
        None,
    )


def test_the_same_workspace_again_updates_its_connection(rpc: Rpc, fake_slack: FakeSlack) -> None:
    first = _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))["connection"]

    again = _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))["connection"]

    assert again["id"] == first["id"]
    assert len(rpc.call("connection.list")["connections"]) == 1


def test_a_token_pasted_over_a_sign_in_another_vault_key_sealed_is_refused_and_keeps_it(
    rpc: Rpc, fake_slack: FakeSlack, isolated_home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))["connection"]
    kept = isolated_home / "credentials" / f"{first['id']}.json"
    sealed = kept.read_bytes()
    monkeypatch.setenv("ATLAS_VAULT_KEY", base64.urlsafe_b64encode(bytes(32)).decode())

    with pytest.raises(RpcError) as refused:
        _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))

    assert refused.value.message == (
        "Atlas can't open a sign-in it kept: it was sealed with a Vault key this Atlas doesn't"
        " have. Put your old Vault key back, or disconnect that app on Connectors and connect it"
        " again."
    )
    assert kept.read_bytes() == sealed


@pytest.mark.parametrize("pasted", ["xoxb-1-bot-token", "xoxe.xoxp-1-rotating", "", "   "])
def test_a_token_that_isnt_a_user_token_is_refused_before_slack_is_asked(
    rpc: Rpc, fake_slack: FakeSlack, pasted: str
) -> None:
    with pytest.raises(RpcError) as refused:
        _connect(rpc, pasted)

    assert "User OAuth Token" in refused.value.message and "xoxp-" in refused.value.message
    assert fake_slack.requests == []
    assert rpc.call("connection.list")["connections"] == []


def test_a_token_slack_refuses_is_refused_with_slacks_reason(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        _connect(rpc, "xoxp-1-never-issued")

    assert refused.value.message == (
        "Slack doesn't accept that token. Copy the User OAuth Token again from your app's"
        " OAuth & Permissions page."
    )
    assert rpc.call("connection.list")["connections"] == []


def test_a_token_missing_a_scope_says_which_and_to_make_the_app_from_the_manifest(
    rpc: Rpc, fake_slack: FakeSlack
) -> None:
    fake_slack.fail("users.info", "missing_scope", needed="users:read")

    with pytest.raises(RpcError) as refused:
        _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))

    assert "users:read" in refused.value.message and "manifest" in refused.value.message
    assert rpc.call("connection.list")["connections"] == []


def test_a_connection_that_never_expires_reads_and_sends_without_refreshing(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack, clock: MovableClock
) -> None:
    _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))
    fake_slack.content(ESOTERIA).add(*TEAM)
    clock.now += timedelta(days=30)

    read = run_tool(fake_openai, rpc, "ReadSlackConversation", {"channel": "#acme-deal"})
    _, events = propose(fake_openai, rpc, {"channel": "#deals", "text": "Acme signed!"})

    assert read["workspace"] == "Esoteria" and read["messages"]
    card = next(e for e in reversed(events) if e["type"] == "approval.update")["payload"]["card"]
    assert card["status"] == "sent"
    assert [p.text for p in fake_slack.content(ESOTERIA).posts if p.channel_id == "C0DEALS"] == [
        "Acme signed!"
    ]
    assert fake_slack.calls("oauth.v2.access") == []


def test_a_token_slack_stops_accepting_asks_for_a_new_one_without_trying_to_refresh(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_slack: FakeSlack
) -> None:
    _connect(rpc, fake_slack.install(ESOTERIA, ROWAN))
    fake_slack.refuse("U0ROWAN", "invalid_auth")

    told = run_tool(fake_openai, rpc, "FindSlackPeopleAndChannels", {"person": "U0ROWAN"})

    assert "needs reconnecting" in told["error"]
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["state"] == "needs_reconnect"
    assert fake_slack.calls("oauth.v2.access") == []


def test_removing_the_workspace_signs_the_token_out_at_slack(
    rpc: Rpc, fake_slack: FakeSlack, isolated_home: Path
) -> None:
    token = fake_slack.install(ESOTERIA, ROWAN)
    connection = _connect(rpc, token)["connection"]

    rpc.call("connection.remove", {"connection_id": connection["id"]})

    assert fake_slack.revoked == [token]
    assert rpc.call("connection.list")["connections"] == []
    assert not (isolated_home / "credentials" / f"{connection['id']}.json").exists()


def test_an_engine_with_no_slack_set_up_at_all_takes_the_token(
    fake_openai: FakeOpenAI, fake_slack: FakeSlack
) -> None:
    providers = Providers(own_app_http=lambda: httpx.AsyncClient(transport=fake_slack))
    member = SlackMember("U0PRIYA", "priya@acme.com", real_name="Priya Rao")
    token = fake_slack.install(ESOTERIA, member)

    app = create_app(openai=fake_openai.client(), providers=providers)
    with rep_client(app) as client, client.websocket_connect("/ws") as socket:
        rpc = Rpc(socket)
        offered = _slack(rpc)["own_app"]
        connection = _connect(rpc, token)["connection"]

    assert offered["kind"] == "token"
    assert (connection["address"], connection["workspace"]["name"]) == (
        "priya@acme.com",
        "Esoteria",
    )
