"""Generic mail send methods defer to Atlas's readable, editable email Send card."""

from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google, connect_microsoft
from tests.api.rpc import Rpc
from tests.api.tool_runs import run_tool
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_microsoft import FakeMicrosoft
from tests.fakes.fake_openai import FakeOpenAI

GOOGLE = "rowan@example.com"
MICROSOFT = "rowan@contoso.com"
MAIL_SENDS = [
    ("google", "gmail.users.messages.send"),
    ("google", "gmail.users.drafts.send"),
    ("microsoft", "me.sendMail"),
    ("microsoft", "me.messages.message.send"),
    ("microsoft", "me.messages.message.reply"),
    ("microsoft", "me.messages.message.replyAll"),
    ("microsoft", "me.messages.message.forward"),
    ("microsoft", "me.mailFolders.mailFolder.messages.message.send"),
    ("microsoft", "me.mailFolders.mailFolder.messages.message.reply"),
    ("microsoft", "me.mailFolders.mailFolder.messages.message.replyAll"),
    ("microsoft", "me.mailFolders.mailFolder.messages.message.forward"),
]


def connect_mail(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
) -> str:
    if provider == "google":
        connect_google(rpc, browser, fake_google, GOOGLE)
        return GOOGLE
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT)
    return MICROSOFT


@pytest.mark.parametrize(("provider", "method"), MAIL_SENDS)
def test_generic_email_send_methods_cannot_create_an_apply_card_or_send(
    provider: str,
    method: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    account = connect_mail(provider, rpc, browser, fake_google, fake_microsoft)
    before = len(fake_google.requests), len(fake_microsoft.requests)
    parameters = {"userId": "me"} if provider == "google" else {}
    if provider == "microsoft" and method != "me.sendMail":
        parameters["message-id"] = "message-one"
        if ".mailFolders." in method:
            parameters["mailFolder-id"] = "inbox"
    called = run_tool(
        fake_openai,
        rpc,
        provider + "_api_call",
        {
            "method": method,
            "account": account,
            "parameters": parameters,
            "body": {},
            "summary": "Send Priya the Thursday update",
        },
    )

    assert called.step["ok"] is False
    assert "DraftExternalMessage" in called.result["error"]
    assert "email Send card" in called.result["error"]
    assert "approval_id" not in called.result
    assert rpc.call("approval.list")["cards"] == []
    assert (len(fake_google.requests), len(fake_microsoft.requests)) == before


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_native_email_route_prepares_the_final_message_on_its_own_card(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    account = connect_mail(provider, rpc, browser, fake_google, fake_microsoft)
    called = run_tool(
        fake_openai,
        rpc,
        "email_send",
        {
            "account": account,
            "to": ["priya@acme.com"],
            "subject": "Thursday",
            "body": "Thursday works.",
        },
    )

    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == called.result["approval_id"]
    assert (card["kind"], card["status"], card["account"]) == ("email.send", "pending", account)
    assert card["body"]["kind"] == "email.send"
    assert card["body"]["email"]["to"] == ["priya@acme.com"]
    assert card["body"]["email"]["subject"] == "Thursday"
    assert card["body"]["email"]["body"] == "Thursday works."
    assert "request" not in card["body"]
    assert fake_google.sent(GOOGLE) == []
    assert fake_microsoft.mailbox(MICROSOFT).sent == []


@pytest.mark.parametrize("provider", ["google", "microsoft"])
def test_generic_search_does_not_offer_mail_sends_as_raw_requests(
    provider: str,
    rpc: Rpc,
    browser: TestClient,
    fake_google: FakeGoogle,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    connect_mail(provider, rpc, browser, fake_google, fake_microsoft)
    result = run_tool(
        fake_openai,
        rpc,
        provider + "_api_search",
        {"query": "send email message draft reply replyAll forward", "max_results": 15},
    ).result
    found: list[dict[str, Any]] = result["methods"]
    assert found
    assert not {method["id"] for method in found} & {
        method for owner, method in MAIL_SENDS if owner == provider
    }


def test_calendar_forward_keeps_its_existing_generic_review(
    rpc: Rpc,
    browser: TestClient,
    fake_microsoft: FakeMicrosoft,
    fake_openai: FakeOpenAI,
) -> None:
    connect_microsoft(rpc, browser, fake_microsoft, MICROSOFT)
    called = run_tool(
        fake_openai,
        rpc,
        "RunMicrosoftMethod",
        {
            "method": "me.events.event.forward",
            "parameters": {"event-id": "event-one"},
            "body": {"toRecipients": [{"emailAddress": {"address": "priya@acme.com"}}]},
            "summary": "Forward the meeting to Priya",
        },
    )

    [card] = rpc.call("approval.list")["cards"]
    assert card["id"] == called.result["approval_id"]
    assert card["kind"] == "microsoft.request"
    assert card["body"]["request"]["method_id"] == "me.events.event.forward"
    assert fake_microsoft.calls("/me/events/event-one/forward") == []
