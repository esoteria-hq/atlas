"""What the Slack and Microsoft Graph source proof suites share
(tests/api/test_proactive_cases_sources_slack.py, _graph.py): each source's rows, how a
delivery is signed and sent, and the rows and Wake-ups it leaves."""

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.source_event_route import MOST_BYTES
from tests.api.proactive_cases_sources import (
    Heard,
    Outcome,
)
from tests.api.test_graph_events import ROUTE as GRAPH_ROUTE
from tests.api.test_graph_events import SECRET as GRAPH_SECRET
from tests.api.test_slack_events import ROOT
from tests.api.test_slack_events import ROUTE as SLACK_ROUTE
from tests.api.test_slack_events import SECRET as SLACK_SECRET
from tests.fakes.clock import MovableClock

type Json = dict[str, Any]


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


# Slack: a signed Events API callback on the profile's route
# (atlas/api/slack_events.py; Slack's v0 signature and five-minute replay fence).

ROOT2 = "1791558100.000200"


@dataclass(frozen=True)
class Slack:
    """One Slack delivery, as data: what differs from a good signed message on the deal channel."""

    event_id: str = "Ev1"
    ts: str = ROOT
    thread_ts: str | None = None
    secret: str = SLACK_SECRET
    stamp_ahead: int = 0
    route: str = SLACK_ROUTE
    team: str = "T1"
    channel: str = "C0DEAL"
    user: str = "U2"
    kind: str = "message"
    subtype: str | None = None
    signature: str | None = None
    connection: str | None = None
    challenge: str | None = "the-challenge"
    no_event_id: bool = False
    oversized: bool = False
    extra: Json = field(default_factory=dict[str, Any])


def slack_body(send: Slack) -> bytes:
    if send.kind == "url_verification":
        return json.dumps(
            {
                "type": "url_verification",
                "token": "t",
                **({"challenge": send.challenge} if send.challenge else {}),
            }
        ).encode()
    event: Json = {
        "type": send.kind,
        "channel": send.channel,
        "user": send.user,
        "ts": send.ts,
        "event_ts": send.ts,
        "text": "The callback preview is obsolete; read actual current data.",
    }
    if send.thread_ts:
        event["thread_ts"] = send.thread_ts
    if send.subtype:
        event["subtype"] = send.subtype
    if send.kind == "reaction_added":
        event = {
            "type": "reaction_added",
            "user": send.user,
            "reaction": "thumbsup",
            "item": {"type": "message", "channel": send.channel, "ts": send.ts},
            "event_ts": send.ts,
        }
    envelope: Json = {
        "type": "event_callback",
        "team_id": send.team,
        "event_time": 1791558000,
        "api_app_id": "A1",
        "event": event,
        **send.extra,
    }
    if not send.no_event_id:
        envelope["event_id"] = send.event_id
    raw = json.dumps(envelope).encode()
    return raw + b" " * (MOST_BYTES + 1) if send.oversized else raw


def slack_post(browser: TestClient, clock: MovableClock, send: Slack, account: str) -> Any:
    raw = slack_body(send)
    stamp = str(int(clock().timestamp()) + send.stamp_ahead)
    digest = hmac.new(
        send.secret.encode(), b"v0:" + stamp.encode() + b":" + raw, hashlib.sha256
    ).hexdigest()
    headers = {
        "x-slack-request-timestamp": stamp,
        "x-slack-signature": send.signature if send.signature is not None else "v0=" + digest,
        "content-type": "application/json",
    }
    if send.connection == "own":
        headers["x-atlas-slack-connection"] = account
    elif send.connection:
        headers["x-atlas-slack-connection"] = send.connection
    return browser.post("/events/slack/" + send.route, content=raw, headers=headers)


OK = Heard(202, duplicate=False)
AGAIN = Heard(202, duplicate=True)
THREAD = ("slack.thread", "C0DEAL:" + ROOT)

SLACK: list[Any] = [
    ("signed-message-wakes", (Slack(),), "", Outcome((OK,), 1, ("admitted",), 1, THREAD)),
    (
        "the-first-look-names-the-thread",
        (Slack(),),
        "",
        Outcome((OK,), 1, ("admitted",), 1, ("connection_id", "version Ev1")),
    ),
    (
        "same-event-again-is-a-duplicate",
        (Slack(), Slack()),
        "",
        Outcome((OK, AGAIN), 1, ("admitted",), 1),
    ),
    (
        "slacks-retry-of-the-same-event-is-a-duplicate",
        (Slack(), Slack(extra={"retry_attempt": 1})),
        "",
        Outcome((OK, AGAIN), 1, None, 1),
    ),
    (
        # Both wait while proactivity is off, so they are admitted together whatever the timing.
        "a-new-event-on-the-same-thread-is-a-new-row-sharing-the-waiting-wake-up",
        (Slack(), Slack(event_id="Ev2", ts=ROOT2, thread_ts=ROOT)),
        "off-then-on",
        Outcome((OK, OK), 2, ("admitted", "admitted"), 1),
    ),
    (
        "a-reply-on-another-thread-is-its-own-row",
        (Slack(), Slack(event_id="Ev2", ts=ROOT2)),
        "",
        Outcome((OK, OK), 2, ("admitted", "admitted"), 2),
    ),
    (
        "an-edit-is-a-change",
        (Slack(subtype="message_changed", extra={}),),
        "",
        Outcome((OK,), 1, None, 1),
    ),
    ("wrong-secret-is-refused", (Slack(secret="wrong-secret"),), "", Outcome((Heard(401),))),
    ("stale-by-301s-is-refused", (Slack(stamp_ahead=-301),), "", Outcome((Heard(401),))),
    ("ahead-by-301s-is-refused", (Slack(stamp_ahead=301),), "", Outcome((Heard(401),))),
    ("300s-old-is-still-fresh", (Slack(stamp_ahead=-300),), "", Outcome((OK,), 1, None, 1)),
    ("missing-signature-is-refused", (Slack(signature=""),), "", Outcome((Heard(401),))),
    ("malformed-signature-is-refused", (Slack(signature="v1=abc"),), "", Outcome((Heard(401),))),
    ("unknown-route-is-not-found", (Slack(route="b" * 32),), "", Outcome((Heard(404),))),
    ("another-workspace-is-forbidden", (Slack(team="TOTHER"),), "", Outcome((Heard(403),))),
    ("an-uncovered-channel-is-forbidden", (Slack(channel="COTHER"),), "", Outcome((Heard(403),))),
    (
        "naming-another-connection-is-forbidden",
        (Slack(connection="f" * 32),),
        "",
        Outcome((Heard(403),)),
    ),
    (
        "naming-its-own-connection-is-accepted",
        (Slack(connection="own"),),
        "",
        Outcome((OK,), 1, None, 1),
    ),
    (
        "url-verification-answers-the-challenge",
        (Slack(kind="url_verification"),),
        "",
        Outcome((Heard(200),)),
    ),
    (
        "url-verification-without-a-challenge-is-bad",
        (Slack(kind="url_verification", challenge=None),),
        "",
        Outcome((Heard(400),)),
    ),
    (
        "a-kind-atlas-doesnt-follow-is-bad",
        (Slack(kind="reaction_added"),),
        "",
        Outcome((Heard(400),)),
    ),
    ("no-delivery-identity-is-bad", (Slack(no_event_id=True),), "", Outcome((Heard(400),))),
    ("too-large-is-refused", (Slack(oversized=True),), "", Outcome((Heard(413),))),
    (
        "refused-then-good-keeps-one",
        (Slack(secret="wrong"), Slack()),
        "",
        Outcome((Heard(401), OK), 1, None, 1),
    ),
    (
        "proactivity-off-keeps-it-unadmitted",
        (Slack(), Slack()),
        "off",
        Outcome((OK, AGAIN), 1, ("waiting",), 0),
    ),
    (
        "proactivity-back-on-wakes-what-waited",
        (Slack(),),
        "off-then-on",
        Outcome((OK,), 1, ("admitted",), 1, THREAD),
    ),
    ("removed-connection-is-not-found", (Slack(),), "removed", Outcome((Heard(404),))),
]


# Microsoft Graph: a change notification on the profile's subscription route
# (atlas/api/graph_events.py): the validation handshake, clientState, subscription, tenant and
# resource fenced; one bad item refuses the batch.


@dataclass(frozen=True)
class Graph:
    items: tuple[Json, ...] = ({},)
    route: str = GRAPH_ROUTE
    validation: str | None = None
    raw: bytes | None = None


def graph_item(**overrides: object) -> Json:
    return {
        "subscriptionId": "sub-calendar",
        "clientState": GRAPH_SECRET,
        "tenantId": "tenant-one",
        "changeType": "updated",
        "resource": "me/events/event-one",
        "resourceData": {"id": "event-one", "@odata.etag": "version-two"},
        **overrides,
    }


LIFECYCLE = {"lifecycleEvent": "reauthorizationRequired", "resource": None, "resourceData": None}
GOOD = Heard(202, duplicates=0)
GRAPH_ONE = ("graph.calendar", "me/events/event-one")

GRAPH: list[Any] = [
    ("a-notice-wakes", (Graph(),), "", Outcome((GOOD,), 1, ("admitted",), 1, GRAPH_ONE)),
    (
        "the-same-notice-again-is-a-duplicate",
        (Graph(), Graph()),
        "",
        Outcome((GOOD, Heard(202, duplicates=1)), 1, None, 1),
    ),
    (
        "two-identical-items-in-one-batch-keep-one",
        (Graph(items=({}, {})),),
        "",
        Outcome((Heard(202, duplicates=1),), 1, None, 1),
    ),
    ("validation-token-is-echoed", (Graph(validation="opaque+token"),), "", Outcome((Heard(200),))),
    (
        "wrong-client-state-is-forbidden",
        (Graph(items=({"clientState": "other"},)),),
        "",
        Outcome((Heard(403),)),
    ),
    (
        "another-subscription-is-forbidden",
        (Graph(items=({"subscriptionId": "other"},)),),
        "",
        Outcome((Heard(403),)),
    ),
    (
        "another-tenant-is-forbidden",
        (Graph(items=({"tenantId": "other"},)),),
        "",
        Outcome((Heard(403),)),
    ),
    (
        "a-resource-outside-the-subscription-is-forbidden",
        (Graph(items=({"resource": "users/other/messages/1"},)),),
        "",
        Outcome((Heard(403),)),
    ),
    (
        "one-bad-item-refuses-the-whole-batch",
        (Graph(items=({}, {"clientState": "other"})),),
        "",
        Outcome((Heard(403),)),
    ),
    ("unknown-route-is-not-found", (Graph(route="e" * 32),), "", Outcome((Heard(404),))),
    ("an-unreadable-body-is-bad", (Graph(raw=b"{not json"),), "", Outcome((Heard(400),))),
    ("too-large-is-refused", (Graph(raw=b"x" * (MOST_BYTES + 1)),), "", Outcome((Heard(413),))),
    ("a-lifecycle-notice-wakes-no-one", (Graph(items=(LIFECYCLE,)),), "", Outcome((GOOD,))),
    ("removed-account-is-not-found", (Graph(),), "removed", Outcome((Heard(404),))),
    (
        "proactivity-off-keeps-it-unadmitted",
        (Graph(),),
        "off",
        Outcome((GOOD,), 1, ("waiting",), 0),
    ),
]
