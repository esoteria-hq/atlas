"""Slack membership changes retain accepted work in conversations the rep can still read."""

import hashlib
import hmac
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from atlas.integrations import slack_events
from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.api.test_instant_sources import eventually, signed_slack_membership
from tests.api.test_slack_events import REP, ROOT, WORKSPACE, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import FakeRouteBroker
from tests.fakes.fake_slack import FakeSlack, SlackMember
from tests.fakes.slack_content import SlackChannel, SlackPost

SECRET = "slack-signing-secret-0123456789"


@pytest.fixture
def route_broker() -> FakeRouteBroker:
    return FakeRouteBroker()


@pytest.fixture
def app_options(route_broker: FakeRouteBroker) -> dict[str, Any]:
    return {"observe_sources": True, "route_broker": route_broker}


@pytest.mark.parametrize("still_member", [True, False])
def test_membership_refresh_preserves_only_still_covered_accepted_changes(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    route_broker: FakeRouteBroker,
    monkeypatch: pytest.MonkeyPatch,
    still_member: bool,
) -> None:
    monkeypatch.setenv("SLACK_SIGNING_SECRET", SECRET)
    fake_slack.content(WORKSPACE).add(
        REP,
        SlackMember("U2", "buyer@acme.com", real_name="Buyer"),
        SlackChannel("C0DEAL", "deal", members=("U1", "U2")),
        SlackPost("C0DEAL", "U2", ROOT, "The current PO is approved. Please prepare the invoice."),
    )
    fake_openai.reply("Connection assessed quietly.")
    connect_slack(rpc, browser, fake_slack, WORKSPACE, REP)
    wait_calls(rpc, fake_openai, 1)
    account = rpc.call("connection.list")["connections"][0]["id"]
    [(key, _original)] = eventually(lambda: slack_events.for_connection(account), bool)
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    raw = payload("BeforeMembershipChange")
    stamp = str(int(clock().timestamp()))
    digest = hmac.new(
        SECRET.encode(), b"v0:" + stamp.encode() + b":" + raw, hashlib.sha256
    ).hexdigest()
    received = browser.post(
        "/events/slack/" + key[:32],
        content=raw,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": "v0=" + digest,
            "x-atlas-slack-connection": account,
        },
    )
    assert received.status_code == 202
    route_broker.slack_channels = ("C0DEAL", "C0NEW") if still_member else ("C0NEW",)
    signed_slack_membership(browser, account, key, int(clock().timestamp()))
    # The listing replaces the channels; the user's DM is kept, as a DM can't be left.
    eventually(
        lambda: slack_events.for_connection(account),
        lambda found: found[0][1].channel_ids == (*route_broker.slack_channels, "D0REP"),
    )
    fake_openai.reply("Verified the retained PO conversation quietly.")
    paths.config_file().write_text("proactivity:\n  enabled: true\n")

    if still_member:
        wait_calls(rpc, fake_openai, 2)
        assert "current PO is approved" in str(fake_openai.requests[-1]["input"])
    else:
        import time

        time.sleep(1.2)
        assert len(fake_openai.requests) == 1


def signed(browser: TestClient, key: str, account: str, raw: dict[str, Any], now: int):
    import json

    body = json.dumps(raw).encode()
    stamp = str(now)
    digest = hmac.new(
        SECRET.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
    ).hexdigest()
    return browser.post(
        "/events/slack/" + key[:32],
        content=body,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": "v0=" + digest,
            "x-atlas-slack-connection": account,
        },
    )


def first_dm_setup(
    rpc: Rpc, browser: TestClient, slack: FakeSlack, model: FakeOpenAI, broker: FakeRouteBroker
) -> tuple[str, str]:
    slack.content(WORKSPACE).add(
        REP,
        SlackMember("U2", "buyer@acme.com", real_name="Buyer"),
        SlackChannel("C0DEAL", "deal", members=("U1", "U2")),
        SlackChannel("D0NEW", kind="im", members=("U1", "U2")),
        SlackPost("D0NEW", "U2", ROOT, "Can we move the pilot start to Monday?"),
    )
    broker.slack_channels = ("C0DEAL",)
    model.reply("Connection assessed quietly.")
    connect_slack(rpc, browser, slack, WORKSPACE, REP)
    wait_calls(rpc, model, 1)
    account = rpc.call("connection.list")["connections"][0]["id"]
    [(key, _original)] = eventually(lambda: slack_events.for_connection(account), bool)
    return account, key


def test_a_first_dm_is_read_and_kept_through_a_list_refresh_while_slacks_list_lags(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    route_broker: FakeRouteBroker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    monkeypatch.setenv("SLACK_SIGNING_SECRET", SECRET)
    account, key = first_dm_setup(rpc, browser, fake_slack, fake_openai, route_broker)
    listed = len(route_broker.ops("slack"))
    raw = json.loads(payload("FirstDm"))
    raw["event"]["channel"] = "D0NEW"
    raw["authorizations"] = [{"team_id": "T1", "user_id": "U1"}]
    fake_openai.reply("Noted the pilot question.")
    assert signed(browser, key, account, raw, int(clock().timestamp())).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    assert "pilot start to Monday" in str(fake_openai.requests[-1]["input"])
    # A message in an unlisted conversation never asks Slack for the whole list again.
    assert len(route_broker.ops("slack")) == listed
    # A later refresh whose listing doesn't show the DM yet keeps it.
    signed_slack_membership(browser, account, key, int(clock().timestamp()))
    eventually(lambda: len(route_broker.ops("slack")), lambda count: count > listed)
    [(_key, refreshed)] = slack_events.for_connection(account)
    assert "D0NEW" in refreshed.channel_ids


def test_another_slack_member_on_the_connection_never_inherits_the_last_ones_dms(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    route_broker: FakeRouteBroker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("SLACK_SIGNING_SECRET", SECRET)
    route_broker.slack_channels = ("C0DEAL", "D0REP")
    fake_openai.reply("Connection assessed quietly.")
    connect_slack(rpc, browser, fake_slack, WORKSPACE, REP)
    wait_calls(rpc, fake_openai, 1)
    account = rpc.call("connection.list")["connections"][0]["id"]
    [(key, _original)] = eventually(lambda: slack_events.for_connection(account), bool)
    route_broker.slack_member, route_broker.slack_channels = "U9", ("C0DEAL",)
    signed_slack_membership(browser, account, key, int(clock().timestamp()))
    eventually(
        lambda: slack_events.for_connection(account),
        lambda found: found[0][1].user_id == "U9",
    )
    [(_key, refreshed)] = slack_events.for_connection(account)
    assert refreshed.channel_ids == ("C0DEAL",)


def test_a_binding_saved_before_member_ids_gains_one_without_fencing_its_work(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    route_broker: FakeRouteBroker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json
    from dataclasses import asdict

    monkeypatch.setenv("SLACK_SIGNING_SECRET", SECRET)
    fake_openai.reply("Connection assessed quietly.")
    connect_slack(rpc, browser, fake_slack, WORKSPACE, REP)
    wait_calls(rpc, fake_openai, 1)
    account = rpc.call("connection.list")["connections"][0]["id"]
    [(key, original)] = eventually(lambda: slack_events.for_connection(account), bool)
    legacy = {name: value for name, value in asdict(original).items() if name != "user_id"}
    (paths.credentials_dir() / f"slack-event-{key}.json").write_text(json.dumps(legacy))
    signed_slack_membership(browser, account, key, int(clock().timestamp()))
    eventually(
        lambda: slack_events.for_connection(account),
        lambda found: found[0][1].user_id == "U1",
    )
    [(_key, refreshed)] = slack_events.for_connection(account)
    assert refreshed.revision == original.revision
