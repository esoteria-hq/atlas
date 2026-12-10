"""Switching an action Off fences cards already waiting for the user's approval."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.finance_chat import switch_finance
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc, RpcError
from tests.api.slack_cards import card_of, connect_esoteria
from tests.api.test_ws_finance_cards import MEMO, connected, writes
from tests.fakes.fake_brex import FakeBrex
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack


@pytest.mark.parametrize("tool", ["email_send", "slack_send", "ProposeFinanceChange"])
def test_switching_off_an_action_refuses_its_waiting_card_before_any_effect(
    tool: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_slack: FakeSlack,
    fake_brex: FakeBrex,
) -> None:
    if tool == "email_send":
        provider = "google"
        connect_google(rpc, browser, fake_google, "user@acme.com")
        args: dict[str, Any] = {"to": ["sam@acme.com"], "subject": "Hello", "body": "Hi Sam"}
    elif tool == "slack_send":
        provider = "slack"
        connect_esoteria(rpc, browser, fake_slack)
        args = {"channel": "C0DEALS", "text": "Hello team"}
    else:
        provider = "brex"
        switch_finance(brex=True)
        connected(rpc, browser, fake_brex)
        args = {"app": "Brex", "action": "memo_set", "arguments": MEMO}
    [account] = [c for c in rpc.call("connection.list")["connections"] if c["provider"] == provider]
    fake_openai.reply(ToolCall(tool, args))
    fake_openai.reply("Your card is ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Prepare this action for me to approve"))
    rpc.call(
        "permission_levels.set",
        {"connection_id": account["id"], "action": tool, "enabled": False},
    )

    with pytest.raises(RpcError, match="switched.*off"):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    [waiting] = rpc.call("approval.list")["cards"]
    assert (waiting["id"], waiting["status"], waiting["lifecycle"].get("decided_by")) == (
        card["id"],
        "pending",
        None,
    )
    assert fake_google.sent("user@acme.com") == []
    assert not any(r.url.path == "/api/chat.postMessage" for r in fake_slack.requests)
    assert writes(fake_brex) == []


def test_switching_off_during_finance_readback_fences_the_later_write(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_brex: FakeBrex
) -> None:
    switch_finance(brex=True)
    connected(rpc, browser, fake_brex)
    [account] = rpc.call("connection.list")["connections"]
    fake_openai.reply(
        ToolCall("ProposeFinanceChange", {"app": "Brex", "action": "memo_set", "arguments": MEMO})
    )
    fake_openai.reply("Your card is ready.")
    session = rpc.call("session.create")["session_id"]
    card = card_of(rpc.submit(session, "Prepare the expense memo for approval"))
    waiting = fake_brex.hold("get_expense_by_id")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    waiting.wait_reached()

    try:
        rpc.call(
            "permission_levels.set",
            {"connection_id": account["id"], "action": "ProposeFinanceChange", "enabled": False},
        )
    finally:
        waiting.release()

    from tests.api.slack_cards import updates_until_settled

    settled = updates_until_settled(rpc)[-1]
    assert settled["status"] == "unknown"
    assert (
        "switched" in settled["lifecycle"]["problem"] and "off" in settled["lifecycle"]["problem"]
    )
    assert writes(fake_brex) == []
