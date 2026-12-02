"""What the event routine tests share (tests/api/test_event_routines_*.py and the other tests that
save an event routine): the engine's options, an event routine saved on a Slack conversation, a
connection warmed up so its first review is done, a Slack thread's payload, and a deal's Open item
the user paused."""

import pytest
from fastapi.testclient import TestClient

from tests.api.model_calls import wait_calls
from tests.api.rpc import Rpc
from tests.api.test_slack_events import configured, deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI
from tests.fakes.fake_slack import FakeSlack


@pytest.fixture
def app_options():
    return {"observe_sources": True}


def event_routine(rpc: Rpc, account: str, name: str):
    return rpc.call(
        "routine.save",
        {
            "name": name,
            "instruction": "Prepare only " + name,
            "trigger": {
                "kind": "event",
                "source": "slack.thread",
                "connection_id": account,
                "resource": "C0DEAL:1791558000.000100",
            },
        },
    )["routine"]


def warm(
    rpc: Rpc, browser: TestClient, slack: FakeSlack, model: FakeOpenAI, clock: MovableClock
) -> str:
    account = configured(rpc, browser, slack, model)
    model.reply("Verified coverage quietly.")
    assert deliver(browser, clock, payload("Warmup")).status_code == 202
    wait_calls(rpc, model, 2)
    return account


def thread_payload(event_id: str, root: str) -> bytes:
    import json

    body = json.loads(payload(event_id))
    body["event"]["ts"] = body["event"]["event_ts"] = root
    return json.dumps(body).encode()


def paused_deal_item(rpc: Rpc, fake_openai: FakeOpenAI, account: str, clock: MovableClock):
    from tests.api.test_open_item_identity import perform
    from tests.api.test_slack_events import ROOT

    session = rpc.call("session.create")["session_id"]
    item = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "add",
            "goal_key": "deal-invoice",
            "text": "Prepare the invoice for the approved PO.",
            "done_when": "The invoice is paid.",
            "next": "Prepare the invoice.",
            "waiting_on": "user",
            "check_at": clock().timestamp() + 86400,
            "source_refs": [
                {"source": "slack.thread", "connection_id": account, "resource": "C0DEAL:" + ROOT}
            ],
            "evidence": "The user asked to follow the invoice.",
        },
    )["item"]
    paused = perform(
        fake_openai,
        rpc,
        session,
        {
            "action": "edit",
            "id": item["id"],
            "expected_revision": 1,
            "monitoring": "paused",
            "inactive_reason": "The user paused the invoice follow-up.",
            "evidence": "User: pause the invoice follow-up.",
        },
    )["item"]
    assert paused["monitoring"] == "paused"
    return session, paused
