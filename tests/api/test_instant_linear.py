"""Linear tells Atlas of a change through the Linear app's one webhook: connecting Linear routes the
rep's organization to a route of their own, and the profile keeps only issues they are part of."""

import hashlib
import hmac
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.integrations import linear_events
from tests.api.rpc import Rpc
from tests.api.test_instant_sources import eventually
from tests.api.test_ws_linear import Linear, connect
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_route_broker import FakeRouteBroker

SECRET = "linear-app-webhook-secret-0123"
TEAM = "11111111-1111-4111-8111-111111111111"


@pytest.fixture
def route_broker() -> FakeRouteBroker:
    return FakeRouteBroker()


@pytest.fixture
def linear_options(
    route_broker: FakeRouteBroker, monkeypatch: pytest.MonkeyPatch
) -> dict[str, Any]:
    monkeypatch.setenv("LINEAR_WEBHOOK_SECRET", SECRET)
    return {"observe_sources": True, "route_broker": route_broker}


def issue_event(**people: Any) -> bytes:
    return json.dumps(
        {
            "organizationId": "org-one",
            "webhookTimestamp": int(time.time() * 1000),
            "type": "Issue",
            "action": "update",
            "data": {"id": "22222222-2222-4222-8222-222222222222", "teamId": TEAM, **people},
        }
    ).encode()


def delivered(browser: TestClient, route: str, raw: bytes, delivery: str) -> Any:
    return browser.post(
        "/events/linear/" + route,
        content=raw,
        headers={
            "Linear-Delivery": delivery,
            "Linear-Signature": hmac.new(SECRET.encode(), raw, hashlib.sha256).hexdigest(),
        },
    ).json()


def test_connecting_linear_routes_the_reps_organization_and_keeps_only_their_issues(
    rpc: Rpc,
    browser: TestClient,
    linear: Linear,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    fake_openai.reply("Connected source assessed privately.")
    account = connect(rpc, browser)

    [bound] = eventually(lambda: linear_events.for_connection(account), bool)
    [asked] = route_broker.ops("linear")
    route = asked["route"]
    assert (bound.ambient, bound.team_id, bound.member_id) == (True, "", "user-rep")
    # Set up as the rep connected, before any issue changes.
    [health] = [h for h in rpc.call("source.list")["connections"] if h["provider"] == "linear"]
    assert health["state"] == "monitoring", health["reason"]

    theirs = delivered(browser, route, issue_event(assigneeId="user-rep"), "assigned")
    followed = delivered(browser, route, issue_event(subscriberIds=["user-rep"]), "followed")
    someone_elses = delivered(browser, route, issue_event(assigneeId="user-other"), "other")

    assert theirs == {"accepted": True, "duplicate": False}
    assert followed == {"accepted": True, "duplicate": False}
    assert someone_elses == {"accepted": False, "duplicate": False}


def test_a_signed_app_revocation_fences_the_connection_and_forgets_its_binding(
    rpc: Rpc,
    browser: TestClient,
    linear: Linear,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    fake_openai.reply("Connection assessed privately.")
    account = connect(rpc, browser)
    eventually(lambda: linear_events.for_connection(account), bool)
    route = route_broker.ops("linear")[0]["route"]
    payload = {
        "organizationId": "org-one",
        "webhookTimestamp": int(time.time() * 1000),
        "type": "OAuthApp",
        "action": "revoked",
        "oauthClientId": "linear-client-id",
    }
    raw = json.dumps(payload).encode()
    assert delivered(browser, route, raw, "app-revoked") == {"accepted": True, "duplicate": False}
    [connection] = rpc.call("connection.list")["connections"]
    assert connection["id"] == account and connection["state"] == "needs_reconnect"
    assert "revoked" in connection["problem"]
    assert linear_events.for_connection(account) == []


def test_an_account_another_profile_holds_is_named_on_its_connection_until_it_is_free(
    rpc: Rpc,
    browser: TestClient,
    linear: Linear,
    fake_openai: FakeOpenAI,
    route_broker: FakeRouteBroker,
) -> None:
    """On 2026-10-22 a second profile connected the same Slack member: the server refused its
    notices, said so only in a log, and the user never heard of a single change."""
    route_broker.refuse = "That Linear member already reaches another profile."
    route_broker.held_elsewhere = True
    fake_openai.reply("Connection assessed privately.")
    connect(rpc, browser)

    def notice() -> str | None:
        [connection] = rpc.call("connection.list")["connections"]
        return connection["notice"]

    said = eventually(notice, bool) or ""
    assert "Linear" in said and "another Atlas profile" in said

    route_broker.refuse, route_broker.held_elsewhere = None, False
    fake_openai.reply("Connection assessed privately.")
    connect(rpc, browser)
    assert eventually(notice, lambda now: now is None) is None
