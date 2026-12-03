"""The month at a glance on the engine: `worth.tally` says what the cards that went out in the
rep's month are worth (each deal once, Grow and Save, never a currency added to another) and how
many cards went with no money to point to, its answers. Routine potential now requires canonical
financial research."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.google_accounts import connect_google
from tests.api.rolodex_page_seeds import write_pilot
from tests.api.rpc import Rpc, RpcError
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

type Json = dict[str, Any]

ACCOUNT = "rowan@example.com"
TO_PRIYA = {"to": ["priya@acme.com"], "subject": "Pilot", "body": "Thursday works."}
PILOT = {
    "book": "grow",
    "amount_cents": 4_000_000,
    "currency": "USD",
    "basis": "Acme pilot",
    "how": "Acme pilot $40,000, from 1 draft that went out; each deal counted once, at its"
    " latest amount",
}


@pytest.fixture(autouse=True)
def connected(rpc: Rpc, browser: TestClient, fake_google: FakeGoogle) -> str:
    return connect_google(rpc, browser, fake_google, ACCOUNT, name="Rowan Holland")


@pytest.fixture(autouse=True)
def pilot() -> None:
    """Priya at Acme, on Acme's open pilot deal of $40,000 read from HubSpot."""
    write_pilot()


def chat_card(fake_openai: FakeOpenAI, rpc: Rpc, email: Json = TO_PRIYA) -> Json:
    """The email card a chat run proposed, waiting for the user's yes as the turn ends."""
    rpc.settle_review_turns()
    fake_openai.reply(ToolCall("email_send", email, call_id="call-1"))
    fake_openai.reply("Drafted it for your yes.")
    session_id = rpc.call("session.create")["session_id"]
    events = rpc.submit(session_id, "Email: " + json.dumps(email))
    return next(
        e for e in events if e["type"] == "approval.request" and e.get("session_id") == session_id
    )["payload"]["card"]


def approve(rpc: Rpc, card: Json) -> None:
    """The rep's yes, and the card going out."""
    rpc.call("approval.decide", {"approval_id": card["id"], "decision": "approve"})
    status = "sending"
    while status in ("pending", "sending"):
        event = rpc.event()
        if event["type"] == "approval.update" and event["payload"]["card"]["id"] == card["id"]:
            status = event["payload"]["card"]["status"]
    assert status == "sent"


def tally_once(rpc: Rpc, answers: int) -> Json:
    """The month's tally once it counts `answers`."""
    deadline = time.monotonic() + HANG_GUARD
    while (tally := rpc.call("worth.tally"))["answers"] != answers:
        assert time.monotonic() < deadline, tally
        time.sleep(0.02)
    return tally


# The user, 2026-11-06: "25 answers" counted every chat reply. An answer is a card's tag (no money
# to point to), so the month's answers are the cards that went with no Grow or Save figure.
def test_the_month_counts_what_went_out_and_the_cards_with_no_money_as_answers(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    fake_openai.reply("Acme is at Proposal.")
    rpc.submit(rpc.call("session.create")["session_id"], "Where is Acme?")
    waiting = chat_card(fake_openai, rpc)
    # A chat reply is no answer, and nothing has gone out yet.
    assert rpc.call("worth.tally") == {"month": "2026-10", "figures": [], "answers": 0}

    approve(rpc, waiting)
    assert tally_once(rpc, 0)["figures"] == [PILOT]
    to_sam = {"to": ["sam@elsewhere.example"], "subject": "Lunch", "body": "Friday?"}
    approve(rpc, chat_card(fake_openai, rpc, to_sam))

    assert tally_once(rpc, 1) == {"month": "2026-10", "figures": [PILOT], "answers": 1}
    assert rpc.call("worth.tally", {"month": "2026-09"}) == {
        "month": "2026-09",
        "figures": [],
        "answers": 0,
    }


def test_a_new_chat_card_ignores_another_chats_buffered_approval(
    fake_openai: FakeOpenAI, rpc: Rpc
) -> None:
    earlier_email = {**TO_PRIYA, "subject": "Earlier pilot", "body": "Monday works."}
    fake_openai.reply(ToolCall("email_send", earlier_email, call_id="earlier-email"))
    fake_openai.reply("The earlier chat's draft waits for your yes.")
    earlier = rpc.call("session.create")["session_id"]
    rpc.call(
        "prompt.submit",
        {"session_id": earlier, "text": "Email Priya: " + json.dumps(earlier_email)},
    )
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("approval.list")["cards"]) or any(
        task["status"] in {"ready", "running"} for task in rpc.call("task.list")["tasks"]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [old] = cards
    rpc.call("ping")

    current = chat_card(fake_openai, rpc)

    assert current["session_id"] != earlier
    assert current["id"] != old["id"]
    assert {card["id"] for card in rpc.call("approval.list")["cards"]} == {
        old["id"],
        current["id"],
    }


def test_a_month_that_names_no_month_is_refused(rpc: Rpc) -> None:
    with pytest.raises(RpcError) as refused:
        rpc.call("worth.tally", {"month": "October"})
    assert refused.value.code == -32602


def test_a_routine_does_not_import_legacy_sent_deal_stakes_as_financial_value(
    fake_openai: FakeOpenAI, rpc: Rpc, connected: str
) -> None:
    routine = rpc.call(
        "routine.save",
        {
            "name": "Pilot follow-up",
            "instruction": "Email Priya that Thursday works",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    quiet = rpc.call(
        "routine.save",
        {
            "name": "Quiet",
            "instruction": "Read",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    assert routine["worth"] == []
    fake_openai.reply(ToolCall("email_send", TO_PRIYA))
    fake_openai.reply("Drafted the follow-up.")
    rpc.call("routine.run", {"routine_id": routine["id"]})
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("approval.list")["cards"]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [card] = cards
    fake_openai.reply("Sent.")
    approve(rpc, card)

    listing = rpc.call("routine.list")
    listed = {r["id"]: r["worth"] for r in listing["routines"]}
    assert listed == {routine["id"]: [], quiet["id"]: []}
    assert listing["worth"] == []
    assert rpc.call("financial.summary")["realized"] == []
    assert rpc.call("worth.tally")["figures"] == [PILOT]  # Legacy compatibility only.
    rpc.call("routine.set", {"routine_id": routine["id"], "enabled": False})
    assert rpc.call("routine.list")["worth"] == []
