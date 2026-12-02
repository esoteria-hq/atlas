"""Dismissing a chat card never wakes Atlas: it is told once, at the start of its next turn, in
Grok Bot's words (`.scratch/chat-cards/issues/03-next-turn-notes.md`)."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation

type Json = dict[str, Any]

ACCOUNT = "sam@acmecloud.com"
REFUSED = "they refused it. Don't do it yourself another way"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")


def test_a_dismissed_chat_draft_wakes_nothing_and_is_told_once_on_the_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"to": ["priya@northwind.io"], "subject": "Q1 pricing", "body": "Thursday?"},
            call_id="call-1",
        )
    )
    fake_openai.reply("Here's the reply to Priya.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft a reply to Priya.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    time.sleep(0.5)
    assert [t for t in rpc.call("task.list", {"session_id": session})["tasks"]][1:] == []

    asked = len(fake_openai.requests)
    fake_openai.reply("OK, leaving Priya for now.")
    rpc.submit(session, "What's next on Northwind?")
    fake_openai.reply("Nothing else today.")
    rpc.submit(session, "Anything else?")

    told = [json.dumps(conversation(r)) for r in fake_openai.requests[asked:]]
    notes = [
        item
        for request in fake_openai.requests[asked:]
        for item in conversation(request)
        if REFUSED in json.dumps(item)
    ]
    assert REFUSED in told[0]
    # Written once into the conversation: every later call reads that one note, none adds another.
    assert len({json.dumps(note) for note in notes}) == 1
