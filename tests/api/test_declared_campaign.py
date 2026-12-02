"""Owned canonical campaign replies use refreshed context and do not repeat provider sends."""

from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas.proactive.event_messages import FRESH_READ
from atlas.store import observations
from atlas.store.db import connect
from tests.api.instantly_chat import ACME_KEY, connect_instantly
from tests.api.open_item_cards import an_open_item
from tests.api.owned_campaign import make_owned_campaign
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_instantly import FakeInstantly
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import until as wait_for


def read_again(body: dict[str, Any]) -> bool:
    """A run's call carrying the changed source's fresh read; a connection review's is not one."""
    sent = str(body.get("input"))
    return FRESH_READ in sent and "connection.ready" not in sent


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True, "look_every": 0.01}


def test_owned_reply_receipt_refreshes_current_conversation_and_prepares_card(
    rpc: Rpc, fake_openai: FakeOpenAI, fake_instantly: FakeInstantly
) -> None:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_openai.reply("Connected outreach assessment quiet.")
    connect_instantly(rpc, fake_instantly)
    wait_for(lambda: len(fake_openai.requests) == 1)
    prepare = make_owned_campaign
    campaign_id, external = prepare(rpc, fake_openai, fake_instantly)
    fake_instantly.add_reply(
        "ws-acme",
        external,
        lead="priya@acme.com",
        to="rep@acme-mail.com",
        text="Please prepare a proposal for next week.",
    )
    item = an_open_item("priya-proposal", "Prepare Priya's proposal.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "Proposal preparation ready",
                "text": "The next proposal stage remains open.",
                "category": "grow",
                "reason": "This conversation can progress an existing opportunity.",
                "open_item": item,
            },
        ),
        when=read_again,
    )
    reconcile(fake_openai, rpc, campaign_id)
    wait_for(
        lambda: any(
            card["title"] == "Proposal preparation ready"
            for card in rpc.call("execution.list")["cards"]
        )
    )
    current = next(body for body in fake_openai.requests if read_again(body))
    assert "Please prepare a proposal" in str(current["input"])
    assert "current_conversation" in str(current["input"])
    assert len([r for r in fake_instantly.requests if r.path.endswith("/activate")]) == 1
    before = len([body for body in fake_openai.requests if read_again(body)])
    reconcile(fake_openai, rpc, campaign_id)
    assert len([body for body in fake_openai.requests if read_again(body)]) == before


def reconcile(fake_openai: FakeOpenAI, rpc: Rpc, campaign_id: str) -> None:
    fake_openai.reply(
        ToolCall("CheckCampaignMailbox", {"campaign_id": campaign_id}, call_id="check"),
        when=lambda body: not read_again(body),
    )
    fake_openai.reply(
        "Requested campaign checked.",
        when=lambda body: not read_again(body),
    )
    rpc.submit(rpc.call("session.create")["session_id"], "Check my owned campaign " + campaign_id)


@pytest.mark.parametrize("oversized", [False, True])
def test_campaign_question_resumes_current_owned_reply_after_context_expiry(
    rpc: Rpc,
    fake_openai: FakeOpenAI,
    fake_instantly: FakeInstantly,
    clock: MovableClock,
    oversized: bool,
) -> None:
    fake_instantly.add_workspace("ws-acme", "Acme Outbound", key=ACME_KEY)
    fake_openai.reply("Connected outreach assessment quiet.")
    connect_instantly(rpc, fake_instantly)
    wait_for(lambda: len(fake_openai.requests) == 1)
    prepare = make_owned_campaign
    campaign_id, external = prepare(rpc, fake_openai, fake_instantly)
    reply_id = fake_instantly.add_reply(
        "ws-acme",
        external,
        lead="priya@acme.com",
        to="rep@acme-mail.com",
        text="Prepare a proposal; choose its start month."
        + (" details" * 3000 if oversized else ""),
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "open_item": an_open_item(),
                "questions": [
                    {
                        "question": "The proposal is prepared. Which start month should it use?",
                        "options": ["March", "April"],
                    }
                ],
            },
        ),
        when=read_again,
    )
    reconcile(fake_openai, rpc, campaign_id)
    wait_for(lambda: any(card["needs_you"] for card in rpc.call("execution.list")["cards"]))
    [card] = [card for card in rpc.call("execution.list")["cards"] if card["needs_you"]]
    question = rpc.call("task.questions", {"task_id": card["id"]})
    # A question left in front of the user ends with their working day (`card_expiry`); one they
    # set aside with Not now comes back the next morning, so it is answered after the reply's
    # context has expired.
    assert rpc.call(
        "execution.attention",
        {"task_id": card["id"], "action": "not_now", "question_id": question["question_id"]},
    )["accepted"]
    clock.now += timedelta(hours=25)
    with closing(connect()) as database:
        observations.forget_context(database, clock().timestamp())
    current_reply(fake_instantly, external, reply_id, clock)
    before = len(
        [request for request in fake_instantly.requests if request.path.endswith("/emails")]
    )
    item = an_open_item("priya-proposal", "Prepare Priya's proposal.")
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {
                "title": "March proposal ready",
                "text": "The current proposal is prepared for March.",
                "category": "grow",
                "reason": "The current scope advances the existing conversation.",
                "open_item": item,
            },
        ),
        when=read_again,
    )
    answered = rpc.call(
        "task.answer",
        {
            "task_id": card["id"],
            "question_id": question["question_id"],
            "text": "March",
        },
    )
    assert answered["accepted"]
    wait_for(
        lambda: (
            rpc.call("execution.get", {"task_id": card["id"]})["card"]["task"]["status"]
            in {"completed", "stopped", "failed"}
        )
    )
    current = rpc.call("execution.get", {"task_id": card["id"]})["card"]
    assert current["title"] == "March proposal ready"
    assert current["id"] == card["id"]
    assert current["task"]["status"] == "completed"
    assert "Current reply: revised delivery scope confirmed." in str(
        fake_openai.requests[-1]["input"]
    )
    assert (
        len([request for request in fake_instantly.requests if request.path.endswith("/emails")])
        > before
    )
    assert (
        len([request for request in fake_instantly.requests if request.path.endswith("/activate")])
        == 1
    )


def current_reply(
    fake_instantly: FakeInstantly, external: str, reply_id: str, clock: MovableClock
) -> None:
    fake_instantly.answer(
        "GET",
        "/api/v2/emails",
        {
            "items": [
                {
                    "id": reply_id,
                    "campaign_id": external,
                    "lead": "priya@acme.com",
                    "from_address_email": "priya@acme.com",
                    "eaccount": "rep@acme-mail.com",
                    "subject": "Updated proposal scope",
                    "body": {"text": "Current reply: revised delivery scope confirmed."},
                    "timestamp_created": clock().isoformat(),
                }
            ]
        },
    )
