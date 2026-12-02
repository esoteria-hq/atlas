"""What Atlas writes on its cards (heading, message, Grow/Save/Answer, an estimated worth, a stuck
reason with its fix) and what the engine refuses of it: a fix it can't carry out, a result saying
nothing waits while its work's approval waits, a heading the heading check refuses."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.atlas_card_results import RESULT, settled
from tests.api.atlas_goals import make_open_item_check
from tests.api.google_accounts import connect_google
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Json, Rpc
from tests.api.widgets import ask
from tests.fakes.clock import MovableClock
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def routine_run(rpc: Rpc, name: str = "Weekly prospects", *, trigger: Json | None = None) -> str:
    routine = rpc.call(
        "routine.save",
        {
            "name": name,
            "instruction": "Find prospects who hired a sales lead",
            "trigger": trigger or {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    return str(rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])


def checked_run(rpc: Rpc) -> str:
    """A run of Atlas's own work, an Open item's check, whose stuck card is its own (a routine
    the user set up shows as stuck on Routines instead)."""
    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly prospects",
            "instruction": "Find prospects who hired a sales lead",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    make_open_item_check(routine["id"])
    return str(rpc.call("routine.run", {"routine_id": routine["id"]})["task_id"])


def one_off(clock: MovableClock) -> Json:
    """A one-off check tomorrow: nothing runs again after a failed run of it, so it is shown."""
    return {"kind": "once", "at": clock().timestamp() + 86400}


def refusals(fake_openai: FakeOpenAI) -> list[str]:
    return [
        json.loads(part["output"])["error"]
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output" and "error" in json.loads(part["output"])
    ]


def test_a_result_carries_atlas_words_its_category_its_estimate_and_its_routine(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    estimate = {
        "amount": 40000,
        "currency": "USD",
        "basis": "a 40-seat plan",
        "how": "40 seats × $1,000 a year",
        "source": "Acme's careers page",
    }
    said = {**RESULT, "estimate": estimate, "evidence": ["The plan is $1,000 a seat a year."]}
    fake_openai.reply(ToolCall("PublishResultCard", said))
    card = settled(rpc, routine_run(rpc))
    assert card["title"] == RESULT["title"]
    assert card["communication"] == RESULT["text"]
    assert (card["category"], card["category_reason"]) == ("grow", RESULT["reason"])
    assert card["estimate"] == {
        "amount_cents": 4_000_000,
        "currency": "USD",
        "basis": "a 40-seat plan",
        "how": "40 seats × $1,000 a year",
        "source": "Acme's careers page",
    }
    assert card["about"] == {"routine": "Weekly prospects", "item": None}
    assert "communication_intent" not in card
    assert (card["stuck_reason"], card["stuck_fix"], card["needs_you"]) == (None, None, False)


def test_the_reps_next_move_has_its_own_line_apart_from_what_happened(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    ask = "Call the three heads of sales this week, Acme first."
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "your_move": ask}))
    card = settled(rpc, routine_run(rpc))
    assert (card["communication"], card["your_move"]) == (RESULT["text"], ask)

    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "your_move": None}))
    assert settled(rpc, routine_run(rpc, "Monthly prospects"))["your_move"] == ""


def test_a_stuck_card_says_what_its_fix_lets_atlas_finish_and_carries_no_move(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    reason = "Connect HubSpot and Atlas checks which prospects are already deals."
    stuck = {**RESULT, "stuck_reason": reason, "stuck_fix": "connect", "connector": "hubspot"}
    fake_openai.reply(ToolCall("PublishResultCard", {**stuck, "your_move": "Call Acme first."}))
    fake_openai.reply(ToolCall("PublishResultCard", {**stuck, "your_move": " "}))
    card = settled(rpc, checked_run(rpc))
    assert [r for r in refusals(fake_openai) if "your_move" in r] != []
    assert (card["communication"], card["stuck_reason"], card["your_move"]) == (
        RESULT["text"],
        reason,
        "",
    )
    assert card["stuck_by_atlas"] is True


def test_a_stuck_result_says_why_with_the_fix_and_the_connector_connect_opens(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    reason = "HubSpot isn't connected, so Atlas can't read which prospects are already deals."
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            {**RESULT, "stuck_reason": reason, "stuck_fix": "connect", "connector": "hubspot"},
        )
    )
    card = settled(rpc, checked_run(rpc))
    assert (card["stuck_reason"], card["stuck_fix"], card["stuck_connector"]) == (
        reason,
        "connect",
        "hubspot",
    )
    assert card["needs_you"] is True
    assert (card["task"]["status"], card["task"]["wait_reason"]) == ("waiting", "blocked")


def test_the_engine_refuses_a_fix_it_cant_carry_out(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    reason = "Atlas can't go on without the rep."
    for fix in [
        {"stuck_fix": "connect", "connector": "myspace"},
        {"stuck_fix": "connect"},
        {"stuck_fix": "take_over"},
        {},
    ]:
        fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "stuck_reason": reason, **fix}))
    fake_openai.reply("Stopping here.")
    card = settled(rpc, routine_run(rpc))
    said = refusals(fake_openai)
    assert len(said) == 4
    assert "myspace" in said[0]
    assert "connector" in said[1]
    assert "cloud computer" in said[2]
    assert "fix" in said[3]
    assert card["stuck_reason"] is None
    assert card["task"]["status"] == "completed"


def test_a_heading_the_heading_check_refuses_is_refused_not_replaced(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "title": "Atlas found prospects"}))
    fake_openai.reply(ToolCall("PublishResultCard", RESULT))
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "heading" in refused
    assert card["title"] == RESULT["title"]


@pytest.mark.parametrize("intent", [{"intent": "result"}, {}], ids=["result", "no intent"])
def test_a_result_saying_nothing_waits_is_refused_while_its_approval_waits(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    intent: Json,
) -> None:
    mailbox = "rep@acme.com"
    fake_openai.reply(
        ToolCall(
            "email_send",
            {
                "account": mailbox,
                "to": ["priya@acme.com"],
                "subject": "Pricing",
                "body": "Here is the pricing we discussed.",
            },
        )
    )
    told = {
        **RESULT,
        "title": "Pricing follow-up drafted",
        "text": "A reply to Priya is drafted.",
        "open_item": an_open_item("priya-pricing", "Send Priya the pricing."),
    }
    fake_openai.reply(ToolCall("PublishResultCard", {**told, **intent}))
    fake_openai.reply(ToolCall("PublishResultCard", {**told, "intent": "prepared_action"}))
    connect_google(rpc, browser, fake_google, mailbox)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["communication"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [refused] = refusals(fake_openai)
    assert "waits" in refused
    assert cards[0]["needs_you"] is True
    assert [review["status"] for review in cards[0]["reviews"]] == ["pending"]


def test_a_card_saying_something_posts_when_approved_is_refused_with_no_approval_card(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    # D2 proactivity-live-cross-thread: "It posts when you approve" with no comment card.
    told = {
        **RESULT,
        "intent": "prepared_action",
        "text": "I've written a comment for ENG-42 that records the acceptance. It posts when you "
        "approve.",
    }
    fake_openai.reply(ToolCall("PublishResultCard", told))
    fake_openai.reply(
        ToolCall("PublishResultCard", {**told, "text": "Acme accepted the quote in writing."})
    )
    card = settled(rpc, routine_run(rpc))
    [refused] = refusals(fake_openai)
    assert "no approval card or question of this work waits" in refused
    assert card["communication"] == "Acme accepted the quote in writing."


def test_an_approval_card_says_where_it_came_from_and_a_chats_says_nothing(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """Its own about line, which holds while the work's result is set aside."""
    mailbox = "rep@acme.com"
    connect_google(rpc, browser, fake_google, mailbox)
    draft = {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi."}
    fake_openai.reply(ToolCall("email_send", draft))
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "intent": "prepared_action"}))
    work = settled(rpc, routine_run(rpc))
    rpc.call("execution.attention", {"task_id": work["id"], "action": "not_now"})
    [routine_card] = rpc.call("approval.list")["cards"]
    assert routine_card["about"] == {"routine": "Weekly prospects", "item": None}

    fake_openai.reply(ToolCall("email_send", {**draft, "subject": "Pricing"}))
    fake_openai.reply("Ready for your Send.")
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Email Priya about pricing")
    chat_card = next(c for c in rpc.call("approval.list")["cards"] if c["id"] != routine_card["id"])
    assert chat_card["about"] is None


def test_every_client_hears_a_waiting_approval_card_take_the_category_its_work_chose(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    """The draft is announced before Atlas chooses the work's Grow, Save or Answer; once it
    does, the open windows hear the draft again with it, not only a later approval.list."""
    mailbox = "rep@acme.com"
    connect_google(rpc, browser, fake_google, mailbox)
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi."},
        )
    )
    fake_openai.reply(ToolCall("PublishResultCard", {**RESULT, "intent": "prepared_action"}))
    settled(rpc, routine_run(rpc))
    heard: dict[str, Json] = {}
    for event in rpc.received():
        if event["type"] in {"approval.request", "approval.update"}:
            card = event["payload"]["card"]
            heard[card["id"]] = card
    [draft] = rpc.call("approval.list")["cards"]
    assert (draft["category"], draft["category_reason"]) == ("grow", RESULT["reason"])
    assert heard[draft["id"]]["category"] == "grow"
    assert heard[draft["id"]]["category_reason"] == RESULT["reason"]


def test_in_a_chat_the_answer_to_atlas_question_leaves_the_draft_sendable(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, fake_google: FakeGoogle
) -> None:
    mailbox = "rep@acme.com"
    connect_google(rpc, browser, fake_google, mailbox)
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi."},
        )
    )
    fake_openai.reply(ask("When should the pilot start?", ["May", "June"]))
    session = rpc.call("session.create")["session_id"]
    rpc.submit(session, "Email Priya about the pilot")
    [task] = rpc.call("task.list", {"session_id": session})["tasks"]
    assert (task["status"], task["wait_reason"]) == ("waiting", "answer")
    assert [card["status"] for card in rpc.call("approval.list")["cards"]] == ["pending"]
    fake_openai.reply("Noted the start date.")
    [before] = rpc.call("approval.list")["cards"]
    rpc.submit(session, "In November")
    [kept] = rpc.call("approval.list")["cards"]
    assert kept["id"] == before["id"]
    assert kept["email"] == before["email"]
    assert kept["status"] == "pending"
    assert kept["review_problem"] is None


def _own_work(rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock) -> None:
    """Atlas's own work that may ask: an Open item's check, whose turn comes at `_check_runs`
    (a first look at a new connection never asks). The replies it takes are scripted after."""
    from tests.api.test_open_items import (
        _tracked,  # pyright: ignore[reportPrivateUsage] - the other test's helper, reused
    )

    _tracked(fake_openai, rpc, clock, "contract-check")


def _check_runs(clock: MovableClock) -> None:
    from datetime import timedelta

    clock.now += timedelta(seconds=61)


def test_a_question_on_atlas_own_card_carries_what_happened_above_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    _own_work(rpc, fake_openai, clock)
    happened = "The quote and the reply to Priya are drafted; only the tier is missing."
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "happened": happened,
                "questions": [
                    {
                        "question": "Which tier should Priya's quote use?",
                        "options": ["Starter", "Growth"],
                    }
                ],
            },
        )
    )
    _check_runs(clock)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["needs_you"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [work] = cards
    assert rpc.call("task.questions", {"task_id": work["id"]})["happened"] == happened
    # It belongs to the question: the card's own words stay as Atlas last wrote them.
    assert (work["communication"], work["your_move"]) == (None, "")
    assert work["title"] == "Which tier should Priya's quote use?"


def test_a_question_asked_after_preparing_a_draft_waits_for_the_answer_beside_the_draft(
    rpc: Rpc,
    browser: TestClient,
    fake_openai: FakeOpenAI,
    fake_google: FakeGoogle,
    clock: MovableClock,
) -> None:
    """Atlas's own work drafts an email, then asks: the work waits on the user's answer (its
    question card), and the draft waits on Approvals as its own card. Neither hides the other."""
    from tests.api.model_calls import wait_calls

    mailbox = "rep@acme.com"
    fake_openai.reply("Nothing in the new account needs the user.")
    connect_google(rpc, browser, fake_google, mailbox)
    wait_calls(rpc, fake_openai, 1)
    _own_work(rpc, fake_openai, clock)
    fake_openai.reply(
        ToolCall(
            "email_send",
            {"account": mailbox, "to": ["priya@acme.com"], "subject": "Pilot", "body": "Hi."},
        )
    )
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            {
                "questions": [
                    {"question": "When should the pilot start?", "options": ["May", "June"]}
                ]
            },
        )
    )
    _check_runs(clock)
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or cards[0]["task"]["status"] in {
        "ready",
        "running",
    }:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    [work] = cards
    assert (work["task"]["status"], work["task"]["wait_reason"]) == ("waiting", "answer")
    assert work["needs_you"] is True
    asked = rpc.call("task.questions", {"task_id": work["id"]})
    assert asked["questions"] == [
        {
            "question": "When should the pilot start?",
            "options": ["May", "June"],
            "answer_kind": "choice",
            "multi_select": False,
            "danger": None,
            "help_text": None,
            "allow_custom": True,
            "dismiss_on_move_on": False,
            "presentation": "question",
            "option_details": {},
        }
    ]
    [draft] = rpc.call("approval.list")["cards"]
    assert draft["status"] == "pending"

    fake_openai.reply("Noted the start date.")
    answered = rpc.call(
        "task.answer",
        {"task_id": work["id"], "question_id": asked["question_id"], "text": "In November"},
    )
    assert answered["accepted"] is True
    [kept] = rpc.call("approval.list")["cards"]
    assert kept["id"] == draft["id"]
    assert kept["email"] == draft["email"]
    assert kept["status"] == "pending"
    assert kept["review_problem"] is None
    settled(rpc, work["id"])
