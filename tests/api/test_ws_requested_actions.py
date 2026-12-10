"""A user's send request prepares a review card, and so does a generic API call that reaches
people."""

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.test_ws_approvals import card_of, decide, updates_until_settled
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI, ToolCall

# A chat's own run streams no steps (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
pytestmark = pytest.mark.usefixtures("streaming_chat")


@pytest.mark.parametrize("bridge", [False, True])
def test_requested_email_waits_for_its_send_card(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, bridge: bool
) -> None:
    connect_google(rpc, browser, fake_google, "rowan@example.com")
    arguments = {"to": ["priya@acme.com"], "subject": "Thursday", "body": "Thursday at 3 works."}
    fake_openai.reply(
        ToolCall(
            "CallDynamicTool" if bridge else "email_send",
            {"namespace": "email", "toolName": "email_send", "arguments": arguments}
            if bridge
            else arguments,
            call_id="send-1",
        )
    )
    fake_openai.reply("Sent.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send Priya an email confirming Thursday at 3")
    assert fake_google.sent("rowan@example.com") == []
    from tests.api.action_decisions import commit

    assert commit(fake_openai, rpc, events)["status"] == "sent"
    step = next(event for event in events if event["type"] == "tool.complete")["payload"]
    assert step["ok"] is True
    assert step["summary"] == "", "the card, not the step, says whether it went"
    assert step["name"] == "DraftExternalMessage"
    assert len(fake_google.sent("rowan@example.com")) == 1
    assert rpc.call("approval.list")["cards"] == []


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_generic_api_outbound_effect_waits_for_its_card(
    provider: str,
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> None:
    if provider == "google":
        connect_google(rpc, browser, fake_google, "rowan@example.com")
        path = "/drive/v3/files/report/permissions"
        summary = "Share the report with Priya"
        fake_google.answer("POST", "www.googleapis.com", path, {"id": "permission-1"})
        arguments = {
            "method": "drive.permissions.create",
            "parameters": {"fileId": "report"},
            "body": {"type": "user", "role": "reader", "emailAddress": "priya@acme.com"},
            "summary": summary,
        }
    else:
        connect_microsoft(rpc, browser, fake_microsoft, "rowan@contoso.com")
        path = "/drives/sales/items/report/invite"
        summary = "Share the report with Priya"
        fake_microsoft.answer("POST", path, {})
        arguments = {
            "method": "drives.drive.items.driveItem.invite",
            "parameters": {"drive-id": "sales", "driveItem-id": "report"},
            "body": {
                "recipients": [{"email": "priya@acme.com"}],
                "roles": ["read"],
                "sendInvitation": True,
            },
            "summary": summary,
        }
    fake_openai.reply(ToolCall(provider + "_api_call", arguments))
    fake_openai.reply("Ready for your review.")
    events = rpc.submit(rpc.call("session.create")["session_id"], summary)
    calls = (
        [call for call in fake_google.calls("www.googleapis.com") if call.url.path == path]
        if provider == "google"
        else fake_microsoft.calls(path)
    )
    assert calls == []
    card = card_of(events)
    assert card["kind"] == provider + ".request"
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    calls = (
        [call for call in fake_google.calls("www.googleapis.com") if call.url.path == path]
        if provider == "google"
        else fake_microsoft.calls(path)
    )
    assert len(calls) == 1
    assert calls[0].body == arguments["body"]


def test_generic_mail_send_defers_to_the_native_email_card_before_sending(
    fake_openai: FakeOpenAI,
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
) -> None:
    import json

    account = "rowan@contoso.com"
    connect_microsoft(rpc, browser, fake_microsoft, account)
    arguments = {
        "account": account,
        "to": ["priya@acme.com"],
        "subject": "Thursday",
        "body": "Thursday at 3 works.",
    }
    fake_openai.reply(
        ToolCall(
            "RunMicrosoftMethod",
            {
                "method": "me.sendMail",
                "body": {
                    "message": {
                        "subject": "Thursday",
                        "body": {"contentType": "Text", "content": "Thursday at 3 works."},
                        "toRecipients": [{"emailAddress": {"address": "priya@acme.com"}}],
                    }
                },
                "summary": "Email Priya confirming Thursday at 3",
            },
            call_id="generic-send",
        )
    )
    fake_openai.reply(
        ToolCall("DraftExternalMessage", {"platform": "email", **arguments}, call_id="native-send")
    )
    fake_openai.reply("Ready for Send.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Send Priya an email confirming Thursday at 3")
    generic_output = next(
        item["output"]
        for item in fake_openai.requests[-1]["input"]
        if item.get("type") == "function_call_output" and item.get("call_id") == "generic-send"
    )
    assert "DraftExternalMessage" in json.loads(generic_output)["error"]
    cards = [event["payload"]["card"] for event in events if event["type"] == "approval.request"]
    [card] = cards
    assert card["kind"] == "email.send"
    assert card["body"]["kind"] == "email.send"
    assert "request" not in card["body"]
    assert card["body"]["email"]["to"] == ["priya@acme.com"]
    assert card["body"]["email"]["subject"] == "Thursday"
    assert card["body"]["email"]["body"] == "Thursday at 3 works."
    assert fake_microsoft.calls("/me/sendMail") == []
    assert fake_microsoft.mailbox(account).sent == []
    decide(rpc, card, "approve")
    assert updates_until_settled(rpc)[-1]["status"] == "sent"
    assert len(fake_microsoft.mailbox(account).sent) == 1
