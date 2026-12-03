"""Left out on their Rolodex page keeps someone out of every draft: an email to them is refused
before any card or draft, saying who left them out (the user, or they asked not to be written to)
and why, driven through the chat WebSocket with the scripted model."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.left_out_pages import left_out, person

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_PRIYA = {
    "to": ["priya@acme.com"],
    "cc": ["dan@acme.com"],
    "subject": "Contract",
    "body": "Hi Priya,\n\nThursday works.",
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def draft(fake_openai: FakeOpenAI, rpc: Rpc, tool: str) -> tuple[Json, list[Json]]:
    """A chat run in which the model calls `tool` once to Priya, copying Dan: what the tool
    answered the model, and the run's events."""
    fake_openai.reply(ToolCall(tool, TO_PRIYA, call_id="call-1"))
    fake_openai.reply("I couldn't.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Email Priya")
    output = next(
        item["output"]
        for item in conversation(fake_openai.requests[-1])
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    )
    return json.loads(output), events


def test_an_email_to_someone_the_user_left_out_is_refused_before_any_card(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    person("Dan Okafor", "dan@acme.com")
    left_out("dan@acme.com", by="user", why="He moved to a competitor")

    result, events = draft(fake_openai, rpc, "email_send")

    assert result == {
        "error": "Atlas leaves Dan Okafor (dan@acme.com) out of every draft: the user asked it"
        " to (He moved to a competitor). The user can lift it by telling Atlas to write to them"
        " again."
    }
    assert "approval.request" not in [e["type"] for e in events]


def test_a_draft_to_someone_who_asked_not_to_be_written_to_is_refused_saying_so(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    person("Priya Shah", "priya@acme.com")
    left_out("priya@acme.com", by="them", why="She asked to be taken off the list")

    result, _ = draft(fake_openai, rpc, "SaveEmailDraft")

    assert result == {
        "error": "Atlas leaves Priya Shah (priya@acme.com) out of every draft: they asked not to"
        " be written to (She asked to be taken off the list)."
    }
    assert fake_google.drafts(ACCOUNT) == []
