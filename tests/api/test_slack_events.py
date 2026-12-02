"""Signed Slack deliveries route one real current conversation through direct Atlas."""

import hashlib
import hmac
import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import paths
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item, on_its_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.slack_chat import connect_slack
from tests.api.test_proactive_card_recovery import finished
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack, SlackMember, SlackWorkspace
from tests.fakes.slack_content import SlackChannel, SlackPost

ROUTE = "a" * 32
SECRET = "slack-signing-test-only-0123456789"
WORKSPACE = SlackWorkspace("T1", "Acme", "acme")
REP = SlackMember("U1", "rep@acme.com", real_name="Rep")
ROOT = "1791558000.000100"


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def configured(rpc: Rpc, browser: TestClient, slack: FakeSlack, model: FakeOpenAI) -> str:
    slack.content(WORKSPACE).add(
        REP,
        SlackMember("U2", "buyer@acme.com", real_name="Buyer"),
        SlackChannel("C0DEAL", "deal", members=("U1", "U2")),
        SlackPost("C0DEAL", "U2", ROOT, "The current PO is approved. Please prepare the invoice."),
    )
    model.reply("Connection assessed quietly.")
    connect_slack(rpc, browser, slack, WORKSPACE, REP)
    wait_calls(rpc, model, 1)
    account = next(
        account["id"]
        for account in rpc.call("connection.list")["connections"]
        if account["provider"] == "slack"
    )
    paths.credentials_dir().mkdir(parents=True, exist_ok=True)
    (paths.credentials_dir() / ("slack-event-" + ROUTE + "-" + account + ".json")).write_text(
        json.dumps(
            {
                "connection_id": account,
                "workspace_id": "T1",
                "channel_ids": ["C0DEAL"],
                "revision": 1,
                "secret": SECRET,
                "user_id": "U1",
            }
        )
    )
    return account


def payload(event_id: str = "Ev1") -> bytes:
    return json.dumps(
        {
            "type": "event_callback",
            "team_id": "T1",
            "event_id": event_id,
            "event_time": 1791558000,
            "api_app_id": "A1",
            "event": {
                "type": "message",
                "channel": "C0DEAL",
                "user": "U2",
                "ts": ROOT,
                "event_ts": ROOT,
                "text": "The callback preview is obsolete; read actual current data.",
            },
        }
    ).encode()


def deliver(
    browser: TestClient,
    clock: MovableClock,
    body: bytes,
    *,
    secret: str = SECRET,
    connection: str | None = None,
):
    stamp = str(int(clock().timestamp()))
    digest = hmac.new(
        secret.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
    ).hexdigest()
    return browser.post(
        "/events/slack/" + ROUTE,
        content=body,
        headers={
            "x-slack-request-timestamp": stamp,
            "x-slack-signature": "v0=" + digest,
            "content-type": "application/json",
            **({"x-atlas-slack-connection": connection} if connection else {}),
        },
    )


def test_signed_message_gets_current_context_then_tracks_the_outcome_and_prepares_one_card(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    configured(rpc, browser, fake_slack, fake_openai)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            file_call(
                {
                    "action": "add",
                    "goal_key": "slack-po-invoice",
                    "text": "Prepare invoice for the approved PO.",
                    "done_when": "The invoice is paid and receipt verified.",
                    "next": "Prepare invoice for review.",
                    "waiting_on": "user",
                    "check_at": clock().timestamp() + 86400,
                    "evidence": (
                        "Actual Slack conversation confirms approved PO; "
                        "payment is still unfinished."
                    ),
                }
            ),
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            on_its_item(
                {
                    "title": "PO handoff ready",
                    "text": "The PO is approved. Invoice preparation is the next step.",
                    "category": "grow",
                    "reason": "The approved PO advances the supported customer opportunity.",
                }
            ),
        )
    )
    response = deliver(browser, clock, payload())
    assert response.status_code == 202
    assert not response.json()["duplicate"]
    wait_calls(rpc, fake_openai, 3)
    cards = rpc.call("execution.list")["cards"]
    assert len(cards) == 1
    card = finished(rpc, cards[0]["id"])
    assert card["category"] == "grow" and card["origin"]["kind"] == "event"
    assert "current PO is approved" in str(fake_openai.requests[1]["input"])
    assert SECRET not in str(fake_openai.requests)
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload()).json()["duplicate"]
    assert len(fake_openai.requests) == before


@pytest.mark.parametrize("case", ["first_dm", "shared_with_a_customer"])
def test_slacks_authorization_for_the_user_admits_a_new_dm_or_a_customers_shared_channel(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    case: str,
) -> None:
    configured(rpc, browser, fake_slack, fake_openai)
    raw = json.loads(payload())
    # Slack names whom the event is delivered for; the channel list may not know it yet.
    raw["authorizations"] = [{"team_id": "T1", "user_id": "U1", "is_bot": False}]
    if case == "first_dm":
        fake_slack.content(WORKSPACE).add(
            SlackChannel("D0NEW", kind="im", members=("U1", "U2")),
            SlackPost("D0NEW", "U2", ROOT, "Can we move the pilot start to Monday?"),
        )
        raw["event"]["channel"] = "D0NEW"
        expected = "pilot start to Monday"
    else:
        # A Slack Connect channel: the event names the customer's workspace.
        raw["team_id"], raw["context_team_id"] = "TCUSTOMER", "TCUSTOMER"
        expected = "current PO is approved"
    fake_openai.reply("Noted.")
    response = deliver(browser, clock, json.dumps(raw).encode())
    assert response.status_code == 202
    wait_calls(rpc, fake_openai, 2)
    assert expected in str(fake_openai.requests[1]["input"])
    someone_else = {**raw, "event_id": "Ev2", "team_id": "T1"}
    someone_else["authorizations"] = [{"team_id": "T1", "user_id": "U9", "is_bot": False}]
    someone_else["event"] = {**raw["event"], "channel": "D0THEIRS"}
    refused = deliver(browser, clock, json.dumps(someone_else).encode())
    assert refused.status_code == 403


@pytest.mark.parametrize("failure", ["signature", "workspace", "channel", "stale"])
def test_unverified_or_uncovered_slack_events_never_investigate(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
    failure: str,
) -> None:
    configured(rpc, browser, fake_slack, fake_openai)
    raw = json.loads(payload())
    secret = SECRET
    if failure == "signature":
        secret = "wrong-secret"
    elif failure == "workspace":
        raw["team_id"] = "TOTHER"
    elif failure == "channel":
        raw["event"]["channel"] = "COTHER"
    if failure == "stale":
        body = json.dumps(raw).encode()
        stamp = str(int(clock().timestamp()) - 301)
        signature = (
            "v0="
            + hmac.new(
                SECRET.encode(), b"v0:" + stamp.encode() + b":" + body, hashlib.sha256
            ).hexdigest()
        )
        response = browser.post(
            "/events/slack/" + ROUTE,
            content=body,
            headers={"x-slack-request-timestamp": stamp, "x-slack-signature": signature},
        )
    else:
        response = deliver(browser, clock, json.dumps(raw).encode(), secret=secret)
    assert response.status_code == (401 if failure in {"signature", "stale"} else 403)
    assert len(fake_openai.requests) == 1
    assert rpc.call("execution.list")["cards"] == []


def test_the_gateway_named_account_picks_its_own_binding_on_the_shared_route(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = configured(rpc, browser, fake_slack, fake_openai)
    other = "f" * 32
    (paths.credentials_dir() / ("slack-event-" + ROUTE + "-" + other + ".json")).write_text(
        json.dumps(
            {
                "connection_id": other,
                "workspace_id": "T2",
                "channel_ids": ["C0OTHER"],
                "revision": 1,
                "secret": SECRET,
            }
        )
    )
    assert deliver(browser, clock, payload()).status_code == 403
    assert deliver(browser, clock, payload(), connection=other).status_code == 403
    fake_openai.reply("The conversation was reviewed quietly.")
    assert deliver(browser, clock, payload(), connection=account).status_code == 202
    wait_calls(rpc, fake_openai, 2)


def test_slack_question_after_context_expiry_still_refreshes_its_exact_conversation(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time
    from datetime import timedelta

    from tests.api.test_proactive_card_recovery import waiting_card

    configured(rpc, browser, fake_slack, fake_openai)
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "heading": "Which contract term?",
                "questions": [
                    {
                        "question": (
                            "Current PO context is read; which pilot term "
                            "should the prepared invoice use?"
                        ),
                        "options": ["One year", "Three years"],
                    }
                ],
            },
        )
    )
    assert deliver(browser, clock, payload()).status_code == 202
    card = waiting_card(rpc)
    question = rpc.call("task.questions", {"task_id": card["id"]})
    # The user sets the question aside until the next morning, so it is still theirs to answer
    # once the day it came in has ended and the event's context has expired.
    assert rpc.call(
        "execution.attention",
        {"task_id": card["id"], "action": "not_now", "question_id": question["question_id"]},
    )["accepted"]
    clock.now += timedelta(hours=25)
    time.sleep(0.7)
    fake_slack.content(WORKSPACE).add(
        SlackPost(
            "C0DEAL",
            "U2",
            "1791650000.000200",
            "Current customer term confirmed as one year.",
            thread_ts=ROOT,
        )
    )
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Invoice preparation ready",
                "text": "The current one-year pilot context is ready.",
                "category": "grow",
                "reason": "Invoice preparation follows the customer's approved PO.",
                "open_item": an_open_item(),
            },
        )
    )
    assert rpc.call(
        "task.answer",
        {"task_id": card["id"], "question_id": question["question_id"], "text": "One year"},
    )["accepted"]
    result = finished(rpc, card["id"])
    assert result["communication"] == "The current one-year pilot context is ready."
    assert "Current customer term confirmed" in str(fake_openai.requests[-1]["input"])
    assert len(rpc.call("execution.list")["cards"]) == 1


def test_paused_slack_receipt_is_durable_and_an_immediate_retry_is_a_duplicate(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    import time

    configured(rpc, browser, fake_slack, fake_openai)
    paths.config_file().write_text("proactivity:\n  enabled: false\n")
    assert deliver(browser, clock, payload()).json() == {"accepted": True, "duplicate": False}
    assert deliver(browser, clock, payload()).json() == {"accepted": True, "duplicate": True}
    time.sleep(0.7)
    assert len(fake_openai.requests) == 1
    fake_openai.reply("The current message was assessed quietly after resume.")
    paths.config_file().write_text("proactivity:\n  enabled: true\n")
    wait_calls(rpc, fake_openai, 2)
    assert "current PO is approved" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


def test_a_signed_deleted_thread_is_absent_evidence_not_a_fulfilled_outcome(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    configured(rpc, browser, fake_slack, fake_openai)
    fake_slack.content(WORKSPACE).posts.clear()
    raw = json.loads(payload())
    raw["event"] = {
        "type": "message",
        "subtype": "message_deleted",
        "channel": "C0DEAL",
        "deleted_ts": ROOT,
        "event_ts": ROOT,
        "previous_message": {"ts": ROOT, "user": "U2"},
    }
    fake_openai.reply("The source is absent; no evidence of outcome completion, no new obligation.")
    assert deliver(browser, clock, json.dumps(raw).encode()).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    assert '"source_deleted": true' in str(fake_openai.requests[-1]["input"])
    assert "may still be unfinished" in str(fake_openai.requests[-1]["input"])
    assert rpc.call("execution.list")["cards"] == []


def test_slack_health_is_scoped_and_removal_fences_old_deliveries(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    account = configured(rpc, browser, fake_slack, fake_openai)
    first = next(
        source for source in rpc.call("source.list")["connections"] if source["provider"] == "slack"
    )
    # Set up as the rep connected: a change routine can rely on it before any message arrives.
    assert first["state"] == "monitoring"
    fake_openai.reply("The source was reviewed quietly.")
    assert deliver(browser, clock, payload()).status_code == 202
    wait_calls(rpc, fake_openai, 2)
    active = next(
        source for source in rpc.call("source.list")["connections"] if source["provider"] == "slack"
    )
    assert active["state"] == "monitoring"
    assert "the one conversation you're in" in active["reason"]
    rpc.call("connection.remove", {"connection_id": account})
    assert deliver(browser, clock, payload("Ev2")).status_code == 404
    assert not list(paths.credentials_dir().glob("slack-event-*.json"))
    assert len(fake_openai.requests) == 2
