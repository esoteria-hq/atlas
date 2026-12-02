"""What the signed sources proof suites share (tests/api/test_proactive_cases_sources_webhooks.py,
_linear.py): each source's rows, how a delivery is signed and sent, and what it is heard as."""

import hashlib
import hmac
import json
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.source_event_route import MOST_BYTES
from tests.api.proactive_cases_sources import (
    Heard,
    Outcome,
    heard,
    rows,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.waits import quiet_for, until

type Json = dict[str, Any]


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


# Custom webhooks: the user's own signed webhook starts its routine
# (atlas/api/custom_webhook_events.py; v1 signature over "<time>:<body>", five-minute fence).


@dataclass(frozen=True)
class Hook:
    delivery: str = "live-1"
    secret: str = "current"
    stamp_ahead: int = 0
    stamp: str | None = None
    route: str | None = None
    data: Json = field(default_factory=lambda: {"buyer": "Acme"})
    raw: bytes | None = None
    drop: str = ""


@dataclass(frozen=True)
class HookOutcome:
    heard: tuple[Heard, ...]
    rows: int = 0
    runs: int = 0
    last_stage: str | None = None


def hook_post(browser: TestClient, clock: MovableClock, send: Hook, route: str, key: str) -> Any:
    body: Json = {
        "delivery_id": send.delivery,
        "event_kind": "po.ready",
        "resource": "po-123",
        "data": send.data,
    }
    body.pop(send.drop, None)
    raw = send.raw if send.raw is not None else json.dumps(body).encode()
    stamp = (
        send.stamp if send.stamp is not None else str(int(clock().timestamp()) + send.stamp_ahead)
    )
    digest = hmac.new(key.encode(), stamp.encode() + b":" + raw, hashlib.sha256).hexdigest()
    return browser.post(
        "/events/custom/" + (send.route or route),
        content=raw,
        headers={"x-atlas-event-time": stamp, "x-atlas-event-signature": "v1=" + digest},
    )


HOOK_OK = Heard(202, duplicate=False)
NAN = (
    b'{"delivery_id":"n","event_kind":"po.ready","resource":"po-1",'
    b'"data":{"buyer":"A","amount":NaN}}'
)

HOOKS: list[Any] = [
    ("a-signed-delivery-runs-its-routine", (Hook(),), "", HookOutcome((HOOK_OK,), 1, 1)),
    (
        "the-same-delivery-again-is-a-duplicate",
        (Hook(), Hook()),
        "",
        HookOutcome((HOOK_OK, Heard(202, duplicate=True)), 1, 1),
    ),
    (
        "a-second-delivery-runs-again-five-minutes-on",
        (Hook(), 5, Hook(delivery="live-2")),
        "",
        HookOutcome((HOOK_OK, HOOK_OK), 2, 2),
    ),
    ("wrong-secret-is-refused", (Hook(secret="wrong"),), "", HookOutcome((Heard(401),))),
    ("stale-by-301s-is-refused", (Hook(stamp_ahead=-301),), "", HookOutcome((Heard(401),))),
    ("ahead-by-301s-is-refused", (Hook(stamp_ahead=301),), "", HookOutcome((Heard(401),))),
    ("300s-old-is-still-fresh", (Hook(stamp_ahead=-300),), "", HookOutcome((HOOK_OK,), 1, 1)),
    ("a-time-of-letters-is-refused", (Hook(stamp="12a4"),), "", HookOutcome((Heard(401),))),
    (
        "a-time-of-seventeen-digits-is-refused",
        (Hook(stamp="1" * 17),),
        "",
        HookOutcome((Heard(401),)),
    ),
    ("an-unknown-route-is-not-found", (Hook(route="c" * 32),), "", HookOutcome((Heard(404),))),
    ("no-delivery-id-is-bad", (Hook(drop="delivery_id"),), "", HookOutcome((Heard(400),))),
    ("a-missing-required-field-is-bad", (Hook(data={}),), "", HookOutcome((Heard(400),))),
    (
        "an-undeclared-field-is-bad",
        (Hook(data={"buyer": "Acme", "price": 1}),),
        "",
        HookOutcome((Heard(400),)),
    ),
    ("a-wrongly-typed-field-is-bad", (Hook(data={"buyer": 7}),), "", HookOutcome((Heard(400),))),
    ("a-non-finite-number-is-bad", (Hook(raw=NAN),), "", HookOutcome((Heard(400),))),
    ("too-large-is-refused", (Hook(raw=b"x" * (MOST_BYTES + 1)),), "", HookOutcome((Heard(413),))),
    ("its-routine-deleted-is-not-found", (Hook(),), "deleted", HookOutcome((Heard(404),))),
    (
        "its-routine-paused-keeps-the-delivery-without-a-run",
        (Hook(),),
        "paused",
        HookOutcome((HOOK_OK,), 1, 0, "held"),
    ),
    (
        "its-routine-resumed-runs-what-waited",
        (Hook(),),
        "paused-then-resumed",
        HookOutcome((HOOK_OK,), 1, 1, "admitted"),
    ),
    (
        "the-old-secret-after-rotation-is-refused",
        (Hook(secret="old"),),
        "rotated",
        HookOutcome((Heard(401),)),
    ),
    ("the-rotated-secret-runs-it", (Hook(),), "rotated", HookOutcome((HOOK_OK,), 1, 1)),
]


# The webhook rows by what they prove: a delivery's signature, time, repeats and the secret's
# rotation; then what it carries, where it goes and its routine's state.
SIGNED_ROWS = (
    "a-signed-delivery-runs-its-routine",
    "the-same-delivery-again-is-a-duplicate",
    "a-second-delivery-runs-again-five-minutes-on",
    "wrong-secret-is-refused",
    "stale-by-301s-is-refused",
    "ahead-by-301s-is-refused",
    "300s-old-is-still-fresh",
    "a-time-of-letters-is-refused",
    "a-time-of-seventeen-digits-is-refused",
    "the-old-secret-after-rotation-is-refused",
    "the-rotated-secret-runs-it",
)
HOOKS_SIGNED = [row for row in HOOKS if row[0] in SIGNED_ROWS]
HOOKS_CARRIED = [row for row in HOOKS if row[0] not in SIGNED_ROWS]


def custom_webhook_delivery(
    sends: tuple[Hook | int, ...],
    before: str,
    outcome: HookOutcome,
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """One row of the custom webhook tables: its routine set up as `before` says, `sends`
    delivered, and what each was heard as, the rows kept and the runs started."""
    routine = rpc.call(
        "routine.save",
        {
            "name": "PO webhook",
            "instruction": "Prepare the PO invoice.",
            "trigger": {"kind": "event", "source": "custom.webhook"},
            "enabled": False,
        },
    )["routine"]["id"]
    made = rpc.call(
        "webhook.create",
        {
            "routine_id": routine,
            "fields": [
                {"name": "buyer", "kind": "string", "required": True},
                {"name": "amount", "kind": "number", "required": False},
            ],
        },
    )
    route, secret = made["route"], made["secret"]
    assert hook_post(browser, clock, Hook(delivery="test"), route, secret).status_code == 202
    assert rpc.call("routine.set", {"routine_id": routine, "enabled": True})["accepted"]
    old = secret
    if before == "rotated":
        secret = rpc.call("webhook.rotate", {"route": route})["secret"]
        assert hook_post(browser, clock, Hook(delivery="test"), route, secret).status_code == 202
        assert rpc.call("routine.set", {"routine_id": routine, "enabled": True})["accepted"]
        clock.now += timedelta(minutes=5)
    if before.startswith("paused"):
        assert rpc.call("routine.set", {"routine_id": routine, "enabled": False})["accepted"]
    if before == "deleted":
        assert rpc.call("routine.delete", {"routine_id": routine})["accepted"]
    kept_before = len(rows("custom.webhook"))
    for _ in range(3):
        fake_openai.reply("The PO event was reviewed quietly.")

    def runs() -> list[Json]:
        listed = rpc.call("routine.list")["routines"]
        return listed[0]["runs"] if listed else []

    answers = iter(outcome.heard)
    for send in sends:
        if isinstance(send, int):
            until(lambda: runs() and runs()[0]["status"] == "completed")
            clock.now += timedelta(minutes=send)
            continue
        key = {"current": secret, "old": old, "wrong": "not-the-secret"}[send.secret]
        heard(hook_post(browser, clock, send, route, key), next(answers))
    if before == "paused-then-resumed":
        assert rpc.call("routine.set", {"routine_id": routine, "enabled": True})["accepted"]
    if outcome.runs:
        until(lambda: len([r for r in runs() if r["status"] == "completed"]) >= outcome.runs)
    else:
        assert quiet_for(1.0, runs), runs()
    kept = rows("custom.webhook")[kept_before:]
    assert len(kept) == outcome.rows, kept
    if outcome.last_stage:
        assert kept[-1]["stage"] == outcome.last_stage, kept
    assert len(runs()) == outcome.runs, runs()


# Linear: a signed delivery on the organization's webhook, for ambient work or a routine
# (atlas/api/linear_events.py): Linear hears 200 for anything it signed, used or not, and a
# delivery over 60 seconds old, another organization's, team's or kind is received unused.

LINEAR_ROUTE = "a" * 32
TEAM = "11111111-1111-4111-8111-111111111111"
LINEAR_SECRET = "webhook-secret-long"


@dataclass(frozen=True)
class Issue:
    delivery: str = "one"
    sent_ago: float = 0
    organization: str = "org-one"
    kind: str = "Issue"
    action: str = "update"
    team: str = TEAM
    issue: str = "22222222-2222-4222-8222-222222222222"
    signature: str | None = None
    route: str = LINEAR_ROUTE
    connection: str | None = None
    oversized: bool = False


def linear_body(send: Issue, now: float) -> bytes:
    data: Json = {"id": send.issue, "teamId": send.team}
    if send.kind == "Comment":
        data = {"id": "c-1", "body": "Looks good", "issueId": send.issue}
    raw = json.dumps(
        {
            "organizationId": send.organization,
            "webhookTimestamp": int((now - send.sent_ago) * 1000),
            "type": send.kind,
            "action": send.action,
            "data": data,
        }
    ).encode()
    return raw + b" " * (MOST_BYTES + 1) if send.oversized else raw


USED = Heard(200, accepted=True, duplicate=False)
SEEN = Heard(200, accepted=True, duplicate=True)
UNUSED = Heard(200, accepted=False, duplicate=False)

LINEAR: list[Any] = [
    (
        "ambient-signed-update-wakes",
        (Issue(),),
        "ambient",
        Outcome((USED,), 1, None, 1, ("linear.issue",)),
    ),
    (
        "ambient-same-body-again-is-a-duplicate",
        (Issue(), Issue(delivery="two")),
        "ambient",
        Outcome((USED, SEEN), 1, None, 1),
    ),
    (
        "ambient-another-issue-is-its-own-change",
        (Issue(), Issue(delivery="two", issue="33333333-3333-4333-8333-333333333333")),
        "ambient",
        Outcome((USED, USED), 2, None, 2),
    ),
    ("a-bad-signature-is-refused", (Issue(signature="bad"),), "ambient", Outcome((Heard(401),))),
    (
        "a-signature-of-another-secret-is-refused",
        (Issue(signature="0" * 64),),
        "ambient",
        Outcome((Heard(401),)),
    ),
    ("sent-61s-ago-is-received-unused", (Issue(sent_ago=61),), "ambient", Outcome((UNUSED,))),
    ("sent-1000s-ago-is-received-unused", (Issue(sent_ago=1000),), "ambient", Outcome((UNUSED,))),
    ("sent-59s-ago-is-used", (Issue(sent_ago=59),), "ambient", Outcome((USED,), 1, None, 1)),
    (
        "another-organization-is-received-unused",
        (Issue(organization="another-org"),),
        "ambient",
        Outcome((UNUSED,)),
    ),
    (
        "a-comment-is-a-kind-atlas-doesnt-follow",
        (Issue(kind="Comment"),),
        "ambient",
        Outcome((UNUSED,)),
    ),
    (
        "no-delivery-identity-is-received-unused",
        (Issue(delivery=""),),
        "ambient",
        Outcome((UNUSED,)),
    ),
    ("an-unknown-route-is-not-found", (Issue(route="b" * 32),), "ambient", Outcome((Heard(404),))),
    (
        "naming-another-connection-is-forbidden",
        (Issue(connection="other"),),
        "ambient",
        Outcome((Heard(403),)),
    ),
    ("too-large-is-refused", (Issue(oversized=True),), "ambient", Outcome((Heard(413),))),
    ("removed-connection-is-not-found", (Issue(),), "ambient-removed", Outcome((Heard(404),))),
    (
        "routine-another-team-is-received-unused",
        (Issue(team="3" * 8 + "-3333-4333-8333-" + "3" * 12),),
        "routine",
        Outcome((UNUSED,)),
    ),
]


class LinearSource:
    """Linear connected as the provider the Linear source suites read: its fixtures, for each
    file's `TestLinear`."""

    @pytest.fixture
    def linear(self) -> Any:
        from tests.api.test_ws_linear import Linear

        return Linear()

    @pytest.fixture
    def fake_providers(self, fake_providers: dict[str, Any], linear: Any) -> dict[str, Any]:
        import httpx

        from atlas.integrations.linear import linear_app
        from atlas.integrations.providers import Provider

        http = httpx.AsyncClient(transport=httpx.MockTransport(linear.answer))
        return {**fake_providers, "linear": Provider(linear_app("client", "secret"), http)}
