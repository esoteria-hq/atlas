"""Conversational typed "yes" approves a single open non-floor card directly in chat."""

import json
from contextlib import closing
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.api.typed_approval import (
    CLICK_ONLY_REPLY,
    is_plain_affirmative,
    needs_a_click,
    open_chat_cards,
)
from atlas.card_kinds import CardKind
from atlas.store import approvals, db
from tests.api.google_accounts import connect_google
from tests.api.rpc import Rpc
from tests.api.widgets import ask
from tests.crm_week.hubspot import MAYAS_RECORDS
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_hubspot import FakeHubSpot
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.reviewer import reviewed
from tests.left_out_pages import left_out, person
from tests.tools import crm_cards
from tests.tools.crm_cards import PILOT
from tests.waits import until

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_SAM: Json = {"to": ["sam@acme.com"], "subject": "Follow-up", "body": "Hi Sam, any news?"}
TO_DANA: Json = {"to": ["dana@acme.com"], "subject": "Update", "body": "Hi Dana, quick update."}
AMOUNT: Json = {"record": PILOT, "changes": {"amount": "25000"}}


@pytest.fixture(autouse=True)
def gmail(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    config.save_rep_timezone("America/New_York")
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


@pytest.fixture
def hubspot(fake_hubspot: FakeHubSpot) -> str:
    fake_hubspot.crm.add(*MAYAS_RECORDS)
    return crm_cards.seed_pages(fake_hubspot)


def _card(rpc: Rpc, card_id: str) -> Json:
    cards = rpc.call("approval.list", {"include_recent": True})["cards"]
    return next(card for card in cards if card["id"] == card_id)


def _settled(rpc: Rpc, card_id: str) -> Json:
    def done() -> Json | None:
        card = _card(rpc, card_id)
        return None if card["status"] in ("pending", "sending") else card

    return until(done)


def _draft(fake_openai: FakeOpenAI, rpc: Rpc, arguments: Json) -> tuple[str, Json]:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("email_send", arguments))
    fake_openai.reply("Draft ready.")
    events = rpc.submit(session, "Draft a follow-up")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    return session, card


def _seed_card(
    session: str,
    *,
    kind: CardKind,
    payload: Json,
    summary: str,
    account: str = "Atlas",
    tool_call_id: str = "seeded-call",
) -> str:
    with closing(db.connect()) as database:
        created = approvals.create_card(
            database,
            session_id=session,
            tool_call_id=tool_call_id,
            connection_id=None,
            account=account,
            kind=kind,
            payload=payload,
            summary=summary,
            now=1_700_000_000.0,
        )
        return created.id


@pytest.mark.parametrize(
    "text",
    [
        "yes",
        "  YES! ",
        "yeah.",
        "yep",
        "yup",
        "sure!",
        "ok",
        "Okay.",
        "go ahead",
        "Send it!",
        "do it.",
        "approve",
        "Approved",
        "looks good",
        "LGTM",
        "ship it!",
        "yes please",
        "yes, go ahead",
        "Yes, send it.",
        "yes,  do it!",
    ],
)
def test_is_plain_affirmative_accepts_short_unambiguous_yes(text: str) -> None:
    assert is_plain_affirmative(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "",
        ".",
        "!",
        "yes?",
        "yes...",
        "yes, but change the date",
        "yes, change the date to Friday",
        "send it if they haven't replied",
        "no",
        "actually hold off",
        "approve the first one",
        "go ahead and also email Dana",
    ],
)
def test_is_plain_affirmative_rejects_edits_conditions_questions_and_negatives(text: str) -> None:
    assert is_plain_affirmative(text) is False


def test_open_chat_cards_and_needs_a_click_enforce_visibility_and_floor(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session, draft = _draft(fake_openai, rpc, TO_SAM)
    payment_id = _seed_card(
        session,
        kind="finance.write",
        payload=FINANCE_PAYLOAD,
        summary="Create a $500 invoice",
    )
    with closing(db.connect()) as database:
        open_cards = open_chat_cards(database, session)
    by_id = {card.id: card for card in open_cards}
    assert set(by_id) == {draft["id"], payment_id}
    assert needs_a_click(by_id[draft["id"]]) is False
    assert needs_a_click(by_id[payment_id]) is True


@pytest.mark.parametrize("phrase", ["yes", "go ahead", "send it"])
def test_typed_affirmative_approves_single_draft_directly_with_zero_llm_call(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle, phrase: str
) -> None:
    session, card = _draft(fake_openai, rpc, TO_SAM)
    asked_before = len(fake_openai.requests)

    accepted = rpc.call(
        "prompt.submit",
        {"session_id": session, "text": phrase, "client_message_id": f"msg-{phrase}"},
    )
    assert accepted["status"] == "streaming"
    events = rpc.events_until_complete(session_id=session)
    assert events[-1]["payload"]["status"] == "complete"

    settled = _settled(rpc, card["id"])
    assert (settled["status"], settled["lifecycle"]["decided_by"]) == ("sent", "typed")
    assert len(fake_google.sent(ACCOUNT)) == 1
    assert fake_google.sent(ACCOUNT)[0].message["To"] == "sam@acme.com"
    assert reviewed(fake_openai) == []
    assert all(
        "The user typed" in json.dumps(conversation(req))
        and "<sent_draft>" in json.dumps(conversation(req))
        for req in fake_openai.requests[asked_before:]
    )
    assert [e for e in events if e["type"] == "approval.request"] == []

    status = rpc.call(
        "prompt.status", {"session_id": session, "client_message_id": f"msg-{phrase}"}
    )
    assert status == {"received": True, "message_id": accepted["message_id"]}

    [record] = rpc.call("trail.list", {"kind": "did"})["records"]
    assert record["answer"]
    assert record["by"] == {"kind": "typed", "name": None}


def test_typed_yes_approves_single_held_crm_action_instead_of_cancelling(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_hubspot: FakeHubSpot, hubspot: str
) -> None:
    rpc.call(
        "permission_levels.set",
        {"connection_id": hubspot, "action": "EditCrmRecord", "level": "needs_approval"},
    )
    fake_openai.reply(ToolCall("EditCrmRecord", AMOUNT, call_id="crm-1"))
    fake_openai.reply("Waiting for your Allow.")
    session = rpc.call("session.create")["session_id"]
    events = rpc.submit(session, "Set the Acme pilot to $25k")
    [card] = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    asked_before = len(fake_openai.requests)

    reply_events = rpc.submit(session, "yes")
    assert reply_events[-1]["payload"]["status"] == "complete"

    settled = _settled(rpc, card["id"])
    assert (settled["status"], settled["lifecycle"]["decided_by"]) == ("sent", "typed")
    assert [write.body for write in fake_hubspot.writes] == [{"properties": {"amount": "25000"}}]
    assert all(
        "your approval card" in json.dumps(conversation(req))
        for req in fake_openai.requests[asked_before:]
    )


def test_typed_yes_on_clear_tool_action_card_approves_via_typed(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Ready.")
    rpc.submit(session, "Start")
    card_id = _seed_card(
        session,
        kind="tool.action",
        payload={
            "tool": "RunAppAction",
            "arguments": {"app": "linear", "action": "add_comment"},
            "context": {"provider": "custom_mcp", "effect": {"kind": "change"}},
        },
        summary="Add a Linear comment",
    )
    asked_before = len(fake_openai.requests)

    events = rpc.submit(session, "yes")
    complete = events[-1]["payload"]
    assert complete["status"] == "complete"
    assert complete["text"] == "Approved: Add a Linear comment."

    updated = _card(rpc, card_id)
    assert updated["status"] != "pending"
    assert updated["lifecycle"]["decided_by"] == "typed"
    assert all(
        "your approval card" in json.dumps(conversation(req))
        for req in fake_openai.requests[asked_before:]
    )


FINANCE_PAYLOAD: Json = {
    "app": "QuickBooks",
    "action": "invoice_create",
    "lines": [["Customer", "Acme"], ["Total", "$500"]],
    "warnings": [],
}
CREDITS_PAYLOAD: Json = {
    "work": "prospect_research",
    "app": "Apollo",
    "action": "Find work emails",
    "prospect_list": "Acme",
    "count": 25,
    "most": 25,
    "unit": "people",
    "credits_each": 1.0,
    "estimated_credits": 25.0,
}


@pytest.mark.parametrize(
    ("kind", "payload", "summary"),
    [
        ("finance.write", FINANCE_PAYLOAD, "Create a $500 invoice"),
        ("credits.spend", CREDITS_PAYLOAD, "Get work emails for 25 people"),
    ],
)
def test_typed_yes_refuses_click_only_money_and_credits_cards(
    fake_openai: FakeOpenAI, rpc: Rpc, kind: CardKind, payload: Json, summary: str
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply("Waiting on your approval.")
    rpc.submit(session, "Prepare the charge")
    card_id = _seed_card(session, kind=kind, payload=payload, summary=summary)
    asked_before = len(fake_openai.requests)

    events = rpc.submit(session, "yes")

    complete = events[-1]["payload"]
    assert complete["status"] == "complete"
    assert "This one needs a click." in complete["text"]
    assert complete["text"] == CLICK_ONLY_REPLY
    assert _card(rpc, card_id)["status"] == "pending"
    assert _card(rpc, card_id)["lifecycle"].get("decided_by") is None
    assert len(fake_openai.requests) == asked_before
    history = rpc.call("session.history", {"session_id": session})["messages"]
    assert history[-1]["role"] == "atlas"
    assert history[-1]["text"] == CLICK_ONLY_REPLY


def test_typed_yes_refuses_floor_locked_many_recipient_draft(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    many = {**TO_SAM, "to": [f"guest{n}@acme.com" for n in range(11)]}
    session, card = _draft(fake_openai, rpc, many)
    asked_before = len(fake_openai.requests)

    events = rpc.submit(session, "yes")

    assert events[-1]["payload"]["status"] == "complete"
    assert "This one needs a click." in events[-1]["payload"]["text"]
    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
    assert len(fake_openai.requests) == asked_before


def test_typed_yes_falls_through_when_two_cards_are_open(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(ToolCall("email_send", TO_SAM, call_id="draft-1"))
    fake_openai.reply(ToolCall("email_send", TO_DANA, call_id="draft-2"))
    fake_openai.reply("Two drafts are ready.")
    events = rpc.submit(session, "Draft emails to Sam and Dana")
    cards = [e["payload"]["card"] for e in events if e["type"] == "approval.request"]
    assert len(cards) == 2
    asked_before = len(fake_openai.requests)

    fake_openai.reply("Which of the two drafts would you like me to send?")
    reply_events = rpc.submit(session, "yes")

    assert len(fake_openai.requests) == asked_before + 1
    assert "Which of the two drafts" in reply_events[-1]["payload"]["text"]
    assert all(_card(rpc, c["id"])["status"] == "pending" for c in cards)
    assert fake_google.sent(ACCOUNT) == []


def test_typed_yes_falls_through_across_families_when_draft_and_payment_are_both_open(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, draft = _draft(fake_openai, rpc, TO_SAM)
    payment_id = _seed_card(
        session,
        kind="credits.spend",
        payload=CREDITS_PAYLOAD,
        summary="Spend 25 credits",
    )
    asked_before = len(fake_openai.requests)

    fake_openai.reply("There are two open cards. Which one do you mean?")
    rpc.submit(session, "yes")

    assert len(fake_openai.requests) == asked_before + 1
    assert _card(rpc, draft["id"])["status"] == "pending"
    assert _card(rpc, payment_id)["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []


def test_spoken_yes_never_uses_typed_approval_fast_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _draft(fake_openai, rpc, TO_SAM)
    asked_before = len(fake_openai.requests)

    fake_openai.reply("Say Send on the card or press Send.")
    rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": "yes",
            "on_screen": {
                "page": "Chats",
                "card": {"id": card["id"], "kind": card["kind"], "summary": card["summary"]},
            },
        },
    )
    rpc.events_until_complete(session_id=session)

    assert len(fake_openai.requests) == asked_before + 1
    assert _card(rpc, card["id"])["status"] == "pending"
    assert _card(rpc, card["id"])["lifecycle"].get("decided_by") is None
    assert fake_google.sent(ACCOUNT) == []


def test_edit_or_conditional_message_never_uses_typed_approval_fast_path(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _draft(fake_openai, rpc, TO_SAM)
    asked_before = len(fake_openai.requests)

    fake_openai.reply("Sure, I will update the date to Friday first.")
    rpc.submit(session, "yes, but change the date to Friday")

    assert len(fake_openai.requests) == asked_before + 1
    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []


def test_typed_yes_surfaces_card_refused_and_leaves_card_pending(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    person("Sam Lee", "sam@acme.com")
    session, card = _draft(fake_openai, rpc, TO_SAM)
    left_out("sam@acme.com", by="them", why="Unsubscribed")
    asked_before = len(fake_openai.requests)

    events = rpc.submit(session, "yes")

    complete = events[-1]["payload"]
    assert complete["status"] == "complete"
    assert "sam@acme.com" in complete["text"]
    assert "Unsubscribed" in complete["text"]
    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
    assert len(fake_openai.requests) == asked_before


def test_typed_yes_does_not_hijack_a_waiting_question(
    fake_openai: FakeOpenAI, rpc: Rpc, fake_google: FakeGoogle
) -> None:
    session, card = _draft(fake_openai, rpc, TO_SAM)
    fake_openai.reply(ask("Should I also check pricing first?", ["Yes", "No"]))
    rpc.submit(session, "Check if anything else is needed")
    asked_before = len(fake_openai.requests)

    fake_openai.reply("Checking pricing first.")
    rpc.submit(session, "yes")

    assert len(fake_openai.requests) == asked_before + 1
    assert _card(rpc, card["id"])["status"] == "pending"
    assert fake_google.sent(ACCOUNT) == []
