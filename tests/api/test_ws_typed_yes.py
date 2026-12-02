"""The user's "send it" while a draft card waits counts as pressing Send (Grok: "'Send it' while
the card is showing counts as pressing Send"), over /ws with a scripted reviewer: Atlas's send now
of exactly the waiting email or reply goes through Auto Review and, allowed, carries out that card
once, decided by the user's typed yes; a different message leaves the card waiting, and so does a
card the floor keeps for the user's click."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.google_data import Mail
from tests.fakes.reviewer import allowed, review, reviewed
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "vivek@esoteria.ai"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    fake_google.mailbox(ACCOUNT).add(
        Mail("t9", "Daniel Ross <daniel@brightwater.com>", "Renewal", text="Can we talk terms?")
    )
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Vivek Kashyap")


def _turn(
    fake_openai: FakeOpenAI, rpc: Rpc, session: str, words: str, call: ToolCall
) -> list[Json]:
    fake_openai.reply(call)
    fake_openai.reply("Done.")
    return rpc.submit(session, words)


def _drafted_then_said(
    fake_openai: FakeOpenAI, rpc: Rpc, drafted: Json, sent: Json
) -> tuple[Json, list[Json]]:
    """Atlas drafts `drafted` on its card; the user says "Send it" and Atlas sends `sent` now:
    the draft card, and the second turn's events."""
    session = rpc.call("session.create")["session_id"]
    events = _turn(fake_openai, rpc, session, "Draft a follow-up", ToolCall("email_send", drafted))
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    said = _turn(
        fake_openai,
        rpc,
        session,
        "Send it",
        ToolCall("email_send", {**sent, "send_now": True}, call_id="send-1"),
    )
    return card, said


def _output(fake_openai: FakeOpenAI, call_id: str) -> Json:
    return json.loads(
        next(
            item["output"]
            for request in reversed(fake_openai.requests)
            for item in conversation(request)
            if item.get("call_id") == call_id and item["type"] == "function_call_output"
        )
    )


def _settled(rpc: Rpc, card_id: str) -> Json:
    """The card once it no longer waits or is being sent, or as it stands once `HANG_GUARD`
    passed."""
    end = time.monotonic() + HANG_GUARD
    card = _card(rpc, card_id)
    while card["status"] in ("pending", "sending") and time.monotonic() < end:
        time.sleep(0.05)
        card = _card(rpc, card_id)
    return card


def _card(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(card for card in cards if card["id"] == card_id)


def test_send_it_sends_exactly_the_waiting_draft_once_on_the_users_typed_yes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    card, events = _drafted_then_said(fake_openai, rpc, TO_SAM, TO_SAM)

    assert _settled(rpc, card["id"])["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.message["To"] == "sam@acme.com"
    assert [e for e in events if e["type"] == "approval.request"] == []
    assert len(reviewed(fake_openai)) == 1
    done = _card(rpc, card["id"])
    assert (done["status"], done["decided_by"]) == ("sent", "typed")
    assert "approval_id" not in _output(fake_openai, "send-1")
    # A chat reply is no record; the email went with no figure, so it is an answer.
    [record] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert record["answer"]
    assert record["by"] == {"kind": "typed", "name": None}


def test_send_it_on_a_waiting_reply_sends_that_reply(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    reply = {"thread_id": "t9", "body": "Tuesday at 10 works."}

    card, _ = _drafted_then_said(fake_openai, rpc, reply, reply)

    assert _settled(rpc, card["id"])["status"] == "sent"
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert _card(rpc, card["id"])["decided_by"] == "typed"


@pytest.mark.parametrize(
    "changed",
    [
        {**TO_SAM, "body": "Hi Sam, are you free Friday?"},
        {**TO_SAM, "to": ["dana@acme.com"]},
    ],
)
def test_a_different_message_leaves_the_waiting_draft_alone(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, changed: Json
) -> None:
    card, _ = _drafted_then_said(fake_openai, rpc, TO_SAM, changed)

    assert _card(rpc, card["id"])["decided_by"] is None
    assert fake_google.sent(ACCOUNT) == []
    assert "DraftExternalMessage" in _output(fake_openai, "send-1")["error"]
    assert [c["id"] for c in rpc.call("approval.list")["cards"]] == [card["id"]]


def test_a_changed_send_can_be_redrafted_for_review_then_sent_exactly_as_reviewed(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    changed = {**TO_SAM, "body": "Hi Sam, are you free Friday?"}
    original, _ = _drafted_then_said(fake_openai, rpc, TO_SAM, changed)
    events = _turn(
        fake_openai,
        rpc,
        original["session_id"],
        "Show me the changed draft",
        ToolCall("email_send", changed, call_id="revised"),
    )
    [updated] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert updated["email"]["body"] == changed["body"]
    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc, original["id"])["status"] == "dismissed"
    rpc.call("approval.decide", {"approval_id": updated["id"], "decision": "approve"})
    assert _settled(rpc, updated["id"])["status"] == "sent"
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body() == "Hi Sam, are you free Friday?\n"


@pytest.mark.parametrize("scope", ["session", "account"])
def test_a_waiting_draft_does_not_hold_an_independent_session_or_account(
    fake_openai: FakeOpenAI, rpc: Rpc, browser: TestClient, fake_google: FakeGoogle, scope: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    events = _turn(fake_openai, rpc, session, "Draft a follow-up", ToolCall("email_send", TO_SAM))
    [original] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    account = ACCOUNT
    arguments = {
        **TO_SAM,
        "subject": "Independent follow-up",
        "body": "An independent send.",
        "send_now": True,
    }
    if scope == "session":
        session = rpc.call("session.create")["session_id"]
    else:
        account = "other@example.test"
        connect_google(rpc, browser, fake_google, account)
        arguments["account"] = account
    _turn(
        fake_openai,
        rpc,
        session,
        "Send the independent email",
        ToolCall("email_send", arguments, call_id="independent"),
    )
    [sent] = fake_google.sent(account)
    assert sent.body() == "An independent send.\n"
    assert _card(rpc, original["id"])["decided_by"] is None


def test_a_direct_send_without_a_waiting_draft_keeps_its_existing_policy(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    events = _turn(
        fake_openai,
        rpc,
        session,
        "Send Sam this email now",
        ToolCall("email_send", {**TO_SAM, "send_now": True}),
    )
    assert not any(e["type"] == "approval.request" for e in events)
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body() == "Hi Sam, any news?\n"


@pytest.mark.parametrize("policy", ["drafts_off", "always_allow", "allow_rule"])
def test_the_users_existing_send_policy_still_applies_beside_a_waiting_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, gmail: str, policy: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    events = _turn(fake_openai, rpc, session, "Draft a follow-up", ToolCall("email_send", TO_SAM))
    [original] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    if policy == "allow_rule":
        rule = "Send Sam follow-ups without asking"
        rpc.call("auto_review.add_rule", {"text": rule, "kind": "allow_automatically"})
        review(fake_openai, allowed(allow_rule=rule))
    else:
        choice = {"drafts_off": True} if policy == "drafts_off" else {"level": "always_allow"}
        rpc.call("permission_levels.set", {"connection_id": gmail, "action": "SendEmail", **choice})
    _turn(
        fake_openai,
        rpc,
        session,
        "Send the new follow-up",
        ToolCall(
            "email_send",
            {**TO_SAM, "body": "A new follow-up.", "send_now": True},
            call_id="allowed-change",
        ),
    )
    [sent] = fake_google.sent(ACCOUNT)
    assert sent.body() == "A new follow-up.\n"
    assert _card(rpc, original["id"])["decided_by"] is None


def test_drafting_then_sending_the_same_contents_in_one_turn_is_not_the_users_typed_yes(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("email_send", TO_SAM, call_id="draft-first"))
    fake_openai.reply(ToolCall("email_send", {**TO_SAM, "send_now": True}, call_id="send-next"))
    fake_openai.reply("Done.")
    events = rpc.submit(session, "Prepare Sam's follow-up")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc, card["id"])["status"] == "pending"
    assert _card(rpc, card["id"])["decided_by"] is None


def test_an_edit_and_send_turn_cannot_approve_its_own_fresh_revised_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    first = _turn(fake_openai, rpc, session, "Draft a follow-up", ToolCall("email_send", TO_SAM))
    [original] = [e["payload"]["card"] for e in first if e["type"] == "approval.request"]
    changed = {**TO_SAM, "body": "A revised follow-up."}
    fake_openai.reply(ToolCall("email_send", changed, call_id="revise-first"))
    fake_openai.reply(ToolCall("email_send", {**changed, "send_now": True}, call_id="send-revised"))
    fake_openai.reply("Done.")
    events = rpc.submit(session, "Make it friendlier and send it")
    [updated] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert updated["email"]["body"] == "A revised follow-up."
    assert fake_google.sent(ACCOUNT) == []
    assert _card(rpc, updated["id"])["status"] == "pending"
    assert _card(rpc, original["id"])["status"] == "dismissed"


def test_a_draft_the_floor_keeps_waits_for_the_users_click(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    many = {**TO_SAM, "to": [f"guest{n}@acme.com" for n in range(11)]}

    card, _ = _drafted_then_said(fake_openai, rpc, many, many)

    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
    assert reviewed(fake_openai) == []
