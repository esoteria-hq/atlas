"""A click on a chat card carries the chat on: Send on a chat draft is done by the engine, then
wakes Atlas with exactly what went out, and Atlas replies in that chat."""

import json
import time
from contextlib import closing
from typing import Any
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from atlas.harness.agent import Agent
from atlas.store import approvals, db, sessions
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.slack_cards import connect_esoteria
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall, conversation
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD, until

type Json = dict[str, Any]

ACCOUNT = "sam@acmecloud.com"
TO_PRIYA = {
    "to": ["priya@northwind.io"],
    "subject": "Q1 pricing after the pilot",
    "body": "Hi Priya,\n\nFree for 20 minutes on Thursday?",
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Sam Patel")


def _drafted(fake_openai: FakeOpenAI, rpc: Rpc) -> tuple[str, Json]:
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here's the reply to Priya."}),
        ToolCall("email_send", TO_PRIYA, call_id="call-1"),
    )
    fake_openai.reply("")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Draft a reply to Priya with the Q1 pricing.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    return session, card


def _reply(rpc: Rpc, session: str) -> list[Json]:
    events: list[Json] = []
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        events.extend(rpc.received())
        if any(e["type"] == "message.complete" and e.get("session_id") == session for e in events):
            return events
        time.sleep(0.05)
    raise AssertionError(f"Atlas didn't reply in the chat within {HANG_GUARD:.0f}s")


def _settled(rpc: Rpc, card_id: str) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while time.monotonic() < deadline:
        for e in rpc.received():
            card = e.get("payload", {}).get("card", {})
            if card.get("id") == card_id and card.get("status") in ("sent", "failed", "unknown"):
                return
        time.sleep(0.05)
    raise AssertionError(f"card {card_id} didn't settle within {HANG_GUARD:.0f}s")


def _model_texts(request: Any) -> str:
    return json.dumps(conversation(request))


def _says(words: str) -> ToolCall:
    return ToolCall("SendToUser", {"content": words, "end_turn": True})


def test_send_on_a_chat_draft_wakes_atlas_with_what_went_out_and_it_replies(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _drafted(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Sent. I'll watch for Priya's answer."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    events = _reply(rpc, session)

    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "priya@northwind.io"
    [told] = [
        text for text in map(_model_texts, fake_openai.requests[asked:]) if "pressed Send" in text
    ]
    assert "The user pressed Send on your email draft card as you wrote it." in told
    assert "<sent_draft>" in told and "Q1 pricing after the pilot" in told
    assert "Don't send it again; continue from here." in told
    assert "it needs a reply" in told
    replies = [e for e in events if e["type"] == "message.complete"]
    assert replies[-1]["payload"]["text"] == "Sent. I'll watch for Priya's answer."


def test_a_send_that_settles_during_the_turns_last_call_still_wakes_atlas(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    """Found by formal/chat_cards (WokenWithItsOutcome): the Send settled during the turn's last
    call."""
    last_call = Hold()
    fake_openai.reply(
        ToolCall("SendToUser", {"content": "Here's the reply to Priya."}),
        ToolCall("email_send", TO_PRIYA, call_id="call-1"),
    )
    fake_openai.reply(last_call, "")
    session = rpc.call("session.create")["session_id"]
    rpc.call("prompt.submit", {"session_id": session, "text": "Draft a reply to Priya."})
    last_call.wait_reached()
    card = until(
        lambda: next(
            (
                e["payload"]["card"]
                for e in rpc.received()
                if e["type"] == "approval.request" and e.get("session_id") == session
            ),
            None,
        )
    )
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    until(lambda: fake_google.sent(ACCOUNT))
    until(lambda: _stored_status(card["id"]) == "sent")
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Sent. I'll watch for Priya's answer."))

    last_call.release()

    told = until(
        lambda: [
            text
            for text in map(_model_texts, fake_openai.requests[asked:])
            if "pressed Send" in text
        ]
    )
    assert len(told) == 1
    assert "The user pressed Send on your email draft card as you wrote it." in told[0]


def _stored_status(card_id: str) -> str | None:
    with closing(db.connect()) as database:
        card = approvals.find_card(database, card_id)
    return card.status if card else None


def test_the_wake_is_no_message_of_the_users_only_atlas_replies_in_the_chat(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, card = _drafted(fake_openai, rpc)
    fake_openai.reply(_says("Sent. I'll watch for Priya's answer."))
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    shown = rpc.call("session.history", {"session_id": session})["messages"]

    assert [(m["role"], m["text"]) for m in shown] == [
        ("rep", "Draft a reply to Priya with the Q1 pricing."),
        ("atlas", "Here's the reply to Priya."),
        ("atlas", "Sent. I'll watch for Priya's answer."),
    ]


def test_an_email_card_from_atlas_s_own_work_wakes_nothing(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str, fake_google: FakeGoogle
) -> None:
    with closing(db.connect()) as database:
        sessions.create_session(database, "routine-run", source="job", model="m", now=1791558000)
        card = approvals.create_card(
            database,
            session_id="routine-run",
            tool_call_id="routine-call",
            connection_id=connected,
            account=ACCOUNT,
            kind="email.send",
            payload={**TO_PRIYA, "cc": [], "bcc": [], "attachments": []},
            summary="Email to priya@northwind.io: Q1 pricing after the pilot",
            now=1791558000,
        )
    asked = len(fake_openai.requests)

    rpc.call("approval.decide", {"approval_id": card.id, "decision": "approve"})
    _settled(rpc, card.id)

    assert len(fake_google.sent(ACCOUNT)) == 1
    assert not any("pressed Send" in _model_texts(r) for r in fake_openai.requests[asked:])
    assert [t for t in rpc.call("task.list")["tasks"] if t["session_id"] == "routine-run"] == []


def test_a_send_gmail_refused_wakes_atlas_saying_nothing_went(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _drafted(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Gmail refused it. Want me to try a different address?"))
    fake_google.refuse_gmail(ACCOUNT, 400)

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    [told] = [
        text for text in map(_model_texts, fake_openai.requests[asked:]) if "pressed Send" in text
    ]
    assert "It was not sent:" in told and "Nothing went out." in told
    assert "<sent_draft>" not in told


def test_drafting_in_a_chat_tells_atlas_it_is_woken_when_the_user_sends(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    _drafted(fake_openai, rpc)

    [result] = [
        item["output"]
        for request in fake_openai.requests
        for item in conversation(request)
        if item.get("call_id") == "call-1" and item["type"] == "function_call_output"
    ][:1]

    told = json.loads(result)["message"]
    assert "Nothing has been sent" in told
    assert "When they press Send you're woken with what went out" in told


def test_send_on_a_chat_slack_message_wakes_atlas_with_what_posted(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_slack: FakeSlack
) -> None:
    connect_esoteria(rpc, browser, fake_slack)
    fake_openai.reply(
        ToolCall("slack_send", {"channel": "#deals", "text": "Pilot signed."}, call_id="call-1")
    )
    fake_openai.reply("Here's the post for #deals.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Tell #deals the pilot is signed.")
    card = next(e for e in events if e["type"] == "approval.request")["payload"]["card"]
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Posted in #deals."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    [told] = [
        text for text in map(_model_texts, fake_openai.requests[asked:]) if "pressed Send" in text
    ]
    assert "The user pressed Send on your Slack message card as you wrote it." in told
    assert "<sent_draft>" in told and "Pilot signed." in told
    assert "Don't send it again; continue from here." in told


def test_the_wake_is_never_a_direction_of_the_users(fake_openai: FakeOpenAI, rpc: Rpc) -> None:
    session, card = _drafted(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Sent."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)

    [told] = [
        text for text in map(_model_texts, fake_openai.requests[asked:]) if "pressed Send" in text
    ]
    assert told.count("The user pressed Send on your email draft card") == 1


def test_editing_before_a_hidden_send_wake_keeps_the_sent_outcome(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _drafted(fake_openai, rpc)
    original = rpc.call("session.history", {"session_id": session})["messages"][0]["id"]
    fake_openai.reply("Sent.")
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    _reply(rpc, session)
    asked = len(fake_openai.requests)
    fake_openai.reply("That email already went; I'll leave it there.")

    rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": "Draft a shorter reply to Priya.",
            "truncate_before_message_id": original,
            "confirm_truncate": True,
        },
    )
    rpc.events_until_complete()

    told = _model_texts(fake_openai.requests[asked])
    assert f"card {card['id']}" in told
    assert "accepted it" in told
    assert len(fake_google.sent(ACCOUNT)) == 1


def test_a_wake_that_cannot_be_admitted_keeps_the_outcome_for_the_next_turn(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, card = _drafted(fake_openai, rpc)
    with patch.object(Agent, "admit", side_effect=RuntimeError("wake admission failed")):
        rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
        deadline = time.monotonic() + HANG_GUARD
        while True:
            cards = rpc.call("approval.list", {"include_recent": True})["cards"]
            if any(c["id"] == card["id"] and c["status"] == "sent" for c in cards):
                break
            assert time.monotonic() < deadline
            time.sleep(0.05)
    asked = len(fake_openai.requests)
    fake_openai.reply("Your email went through.")

    rpc.submit(session, "Did the email go?")

    told = _model_texts(fake_openai.requests[asked])
    assert f"card {card['id']}" in told
    assert "accepted it" in told


def test_a_wake_from_send_that_fails_still_shows_in_the_chats_job(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, card = _drafted(fake_openai, rpc)
    [drafting, *_] = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
    fake_openai.fail(400, "invalid_request_error")

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})

    deadline = time.monotonic() + HANG_GUARD
    while True:
        [job, *_] = rpc.call("task.list", {"session_id": session, "latest": True})["tasks"]
        if job["status"] == "failed":
            break
        assert time.monotonic() < deadline, "the woken turn never failed"
        time.sleep(0.05)
    assert job["id"] != drafting["id"]


def test_discard_on_a_chat_draft_wakes_atlas_and_it_replies(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _drafted(fake_openai, rpc)
    asked = len(fake_openai.requests)
    fake_openai.reply(_says("Got it — you discarded the draft, so nothing went out."))

    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "dismiss"})
    events = _reply(rpc, session)

    assert fake_google.sent(ACCOUNT) == []
    [told] = [
        text for text in map(_model_texts, fake_openai.requests[asked:]) if "discarded" in text
    ]
    assert "The user discarded your email draft card" in told
    assert "nothing went out" in told
    replies = [e for e in events if e["type"] == "message.complete"]
    assert (
        replies[-1]["payload"]["text"] == "Got it — you discarded the draft, so nothing went out."
    )
