"""A message Atlas writes never says a file goes with it unless one does: an email, Slack message
or text whose words say something is attached, with no file in its attachments, is refused before
any card or draft, saying how to fix it. Live, Dana's reply said "the executed copy is attached"
with nothing attached (run 2026-11-16-08-01-58-31479). Driven through the chat WebSocket with the
scripted model."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas.tools import attachment_claims
from atlas.tools.declarations import tools_where
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
SAYS_ATTACHED = (
    "Hi Dana,\n\nThe pilot order form is signed. The executed copy is attached.\n\nBest,"
)
SAYS_IT_PLAINLY = "Hi Dana,\n\nThe pilot order form is signed in DocuSign.\n\nBest,"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def _email(body: str) -> Json:
    return {"to": ["dana@northwind.io"], "subject": "Order form", "body": body}


def _answers(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for item in conversation(fake_openai.requests[-1])
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("DraftExternalMessage", {"platform": "email", **_email(SAYS_ATTACHED)}),
        ("SaveEmailDraft", _email(SAYS_ATTACHED)),
    ],
    ids=["draft-card", "mailbox-draft"],
)
def test_an_email_saying_a_file_is_attached_with_none_is_refused_then_fixed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, tool: str, args: Json
) -> None:
    fixed = {**args, "body": SAYS_IT_PLAINLY}
    fake_openai.reply(ToolCall(tool, args, call_id="call-1"))
    fake_openai.reply(ToolCall(tool, fixed, call_id="call-2"))
    fake_openai.reply("Drafted.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Tell Dana the order form is signed")

    refused = _answers(fake_openai, "call-1")
    assert "is attached" in refused.get("error", ""), refused
    assert "attachments" in refused["error"], refused
    assert "error" not in _answers(fake_openai, "call-2")
    drafted = [e for e in events if e["type"] == "approval.request"]
    saved = fake_google.drafts(ACCOUNT)
    bodies = [str(e) for e in drafted] + [str(d) for d in saved]
    assert len(bodies) == 1, bodies
    assert "is attached" not in bodies[0], bodies


@pytest.mark.parametrize(
    "body",
    [
        "The executed copy is attached.",
        "I've attached the signed form.",
        "Please find attached the order form.",
        "Attached is the quote you asked for.",
        "See attached for the details.",
        "I'm attaching the deck now.",
        "The contract is enclosed.",
        "Hi Priya, renewal attached.",
        "Signed copy attached, thanks.",
        "Attached: pricing.pdf",
    ],
)
def test_words_that_say_a_file_goes_with_the_message_need_a_file(body: str) -> None:
    assert attachment_claims.refusal({"body": body}) is not None
    assert attachment_claims.refusal({"body": body, "attachments": []}) is not None
    assert attachment_claims.refusal({"body": body, "attachments": [{"path": "/f.pdf"}]}) is None


@pytest.mark.parametrize(
    "body",
    [
        "Thanks for the contract you attached; our legal team is reading it.",
        "We read the deck they attached.",
        "The redlines she attached look fine.",
        "Could you attach the W-9 when you reply?",
        "I'll send the attachment once it is signed.",
        "> I've attached the redlines.\n\nThanks, reading them now.",
        "The order form is signed in DocuSign.",
    ],
)
def test_words_about_a_file_that_doesnt_go_with_the_message_pass(body: str) -> None:
    assert attachment_claims.refusal({"body": body}) is None


def test_every_tool_that_writes_a_message_with_files_takes_the_rule() -> None:
    assert tools_where(attachment_claims.applies) >= {
        "SendEmail",
        "SaveEmailDraft",
        "DraftExternalMessage",
        "SendSlackMessage",
        "SendIMessage",
    }
