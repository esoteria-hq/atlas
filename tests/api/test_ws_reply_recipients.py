"""A reply's card always names whom it goes to: the person it answers when the thread's newest
message names nobody to answer, and no card at all when nobody can be found."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TAYLOR = "Taylor Kim <taylor@monk.com>"


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


def drafted(fake_openai: FakeOpenAI, rpc: Rpc) -> list[Json]:
    """A chat run in which the model drafts a reply on thread t1, naming no one; its events."""
    fake_openai.reply(ToolCall("email_send", {"thread_id": "t1", "body": "I'm in."}, call_id="c1"))
    fake_openai.reply("Done.")
    session_id = rpc.call("session.create")["session_id"]
    return rpc.submit(session_id, "Tell Taylor I'm in for Wednesday.")


def said(fake_openai: FakeOpenAI) -> str:
    for request in fake_openai.requests:
        for item in conversation(request):
            if item.get("call_id") == "c1" and item["type"] == "function_call_output":
                return str(item["output"])
    raise AssertionError("no output for c1")


def test_a_reply_after_the_users_own_note_to_nobody_goes_to_whom_it_answers(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    mailbox = fake_google.mailbox(ACCOUNT)
    mailbox.add(Mail("t1", TAYLOR, "Come run with us", text="Wednesday?", received=1))
    # The user's own newest message went to nobody it names (a Bcc to themselves).
    mailbox.add(
        Mail("t1", f"Rowan <{ACCOUNT}>", "Re: Come run with us", text="noted", to="", received=2)
    )

    events = drafted(fake_openai, rpc)

    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    assert card["email"]["replying_to"]["sender"] == TAYLOR
    assert card["email"]["to"] == [TAYLOR]


def test_a_reply_that_reaches_nobody_makes_no_card_and_says_why(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    # Only the user wrote in it, to nobody it names.
    fake_google.mailbox(ACCOUNT).add(
        Mail("t1", f"Rowan <{ACCOUNT}>", "Notes", text="noted", to="", received=1)
    )

    events = drafted(fake_openai, rpc)

    assert not [e for e in events if e["type"] == "approval.request"]
    assert "who this reply goes to" in json.loads(said(fake_openai))["error"]
