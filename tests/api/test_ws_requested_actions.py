"""A user's send request prepares a review card, and so does a generic API call that reaches
people."""

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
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
