"""Work the Round started never reads the user's money apps either: a Wake-up the Round started for
an Open item, a routine the Round set up and the research on the money a card of theirs is worth
are refused a read before the app hears of it, while a Wake-up an app's change woke, and research
on a card of the user's own, keep their money reads, as the user's chat does
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from atlas import config
from atlas.store import heartbeat_file, routines
from atlas.store.db import connect
from atlas.tools.unasked_money import REFUSED
from tests.api.atlas_card_results import RESULT
from tests.api.finance_chat import connect_brex
from tests.api.google_accounts import connect_google
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.routine_tool_calls import creates
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import (
    first_message,
    for_item,
    is_round,
    is_wake_up,
    start,
)
from tests.api.test_rounds_never_read_money_apps import PRIYA, READ, answered, tool_output
from tests.api.test_source_observers import gmail_tells_atlas
from tests.fakes.clock import MovableClock
from tests.fakes.fake_brex import FakeBrex
from tests.fakes.fake_google import FakeGoogle
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, conversation
from tests.fakes.fake_typesafe import FakeTypeSafe
from tests.fakes.google_data import Mail
from tests.fakes.side_calls import is_financial_call
from tests.waits import HANG_GUARD

SPEND = "Read this week's Brex card spend and note anything over $100."


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def decision_model() -> FakeTypeSafe:
    return FakeTypeSafe(yes={"buyer": 0.6})


@pytest.fixture
def app_options(decision_model: FakeTypeSafe) -> dict[str, Any]:
    return {
        "run_briefs": False,
        "own_work": {"rounds", "tidy_up"},
        "observe_sources": True,
        "decider": decision_model,
    }


def _until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def _a_round_with_brex(
    rpc: Rpc, browser: TestClient, fake_brex: FakeBrex, fake_openai: FakeOpenAI
) -> int:
    """Brex connected and a standing check for the round: the Brex calls made so far. Atlas's
    review of the new connection has ended by then, so it leaves no card of its own."""
    config.save_rep_timezone("UTC")
    heartbeat_file.add("Tell me if a big customer goes quiet")
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    connect_brex(rpc, browser, fake_brex, PRIYA)
    wait_calls(rpc, fake_openai, 1)
    return len(fake_brex.tool_calls)


def test_a_wake_up_the_round_started_never_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    item = an_open_item("acme-renewal", "Acme's renewal invoice is due.")
    fake_openai.reply(start(item, "Acme's renewal invoice is due today."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("RunFinanceRead", READ, call_id="wake-read"), when=for_item(item))
    fake_openai.reply("Couldn't read Brex.", when=for_item(item))

    clock.now = at(9)
    _until(lambda: answered(fake_openai, "wake-read"))

    assert tool_output(fake_openai, "wake-read")["error"] == REFUSED
    assert len(fake_brex.tool_calls) == calls


def test_a_routine_the_round_set_up_never_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    routine = {
        "name": "Brex spend look",
        "prompt": f"{SPEND}\nFinished when: the week's spend is read.",
        "goal": "brex-spend-this-week",
        "at": "2026-10-09T09:30",
    }
    creates(fake_openai, routine, when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Set a look."}), when=is_round)

    def the_routines_run(body: dict[str, Any]) -> bool:
        return first_message(body).startswith("This run of Brex spend look")

    fake_openai.reply(
        ToolCall("RunFinanceRead", READ, call_id="routine-read"), when=the_routines_run
    )
    fake_openai.reply("Couldn't read Brex.", when=the_routines_run)

    clock.now = at(9)
    _until(lambda: len(rpc.call("routine.list")["routines"]) == 1)
    clock.now = at(9, 31)
    _until(lambda: answered(fake_openai, "routine-read"))

    assert tool_output(fake_openai, "routine-read")["error"] == REFUSED
    assert len(fake_brex.tool_calls) == calls


def test_a_wake_up_an_apps_change_woke_still_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 2)

    def noticed(body: dict[str, Any]) -> bool:
        opening = first_message(body)
        return is_wake_up(body) and "A change Atlas noticed" in opening and "Pilot PO" in opening

    fake_openai.reply(ToolCall("RunFinanceRead", READ, call_id="event-read"), when=noticed)
    fake_openai.reply("Read the week's spend.", when=noticed)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Pilot PO",
            text="The pilot PO is attached. Did our card payment go through?",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    _until(lambda: answered(fake_openai, "event-read"))

    assert "error" not in tool_output(fake_openai, "event-read")
    assert len(fake_brex.tool_calls) > calls


def test_the_users_answer_in_a_wake_up_the_round_started_lets_it_read_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    item = an_open_item("acme-renewal", "Acme's renewal invoice is due.")
    asked = {
        "questions": [{"question": "Check Brex for Acme's charge?", "options": ["Yes", "No"]}],
        "open_item": item,
    }
    fake_openai.reply(start(item, "Acme's renewal invoice is due today."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("AskUserQuestion", asked), when=for_item(item))
    fake_openai.reply(
        ToolCall("RunFinanceRead", READ, call_id="answered-read"), when=for_item(item)
    )
    fake_openai.reply("Read Brex.", when=for_item(item))

    clock.now = at(9)
    _until(lambda: any(card["needs_you"] for card in rpc.call("execution.list")["cards"]))
    (card,) = [card for card in rpc.call("execution.list")["cards"] if card["needs_you"]]
    question = rpc.call("task.questions", {"task_id": card["task"]["id"]})
    answer = {"task_id": card["task"]["id"], "question_id": question["question_id"], "text": "Yes"}
    assert rpc.call("task.answer", answer)["accepted"]
    _until(lambda: answered(fake_openai, "answered-read"))

    assert "error" not in tool_output(fake_openai, "answered-read")
    assert len(fake_brex.tool_calls) > calls


def test_the_users_try_again_on_a_stuck_wake_up_the_round_started_lets_it_read_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    item = an_open_item("acme-renewal", "Acme's renewal invoice is due.")
    stuck = {
        "title": "Acme's renewal check is stuck",
        "text": "Atlas couldn't finish looking at Acme's renewal.",
        "category": "answer",
        "reason": "Keeps Acme's renewal on track.",
        "stuck_reason": "Atlas needs you to try this again.",
        "stuck_fix": "try_again",
        "open_item": item,
    }
    fake_openai.reply(start(item, "Acme's renewal invoice is due today."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("PublishResultCard", stuck), when=for_item(item))

    clock.now = at(9)

    def stuck_card() -> dict[str, Any] | None:
        for card in rpc.call("execution.list")["cards"]:
            if card["stuck_fix"] == "try_again" and card["task"]["wait_reason"] == "blocked":
                return card
        return None

    _until(lambda: stuck_card() is not None)
    card = stuck_card()
    assert card is not None
    fake_openai.reply(ToolCall("RunFinanceRead", READ, call_id="again-read"), when=for_item(item))
    fake_openai.reply("Read Brex.", when=for_item(item))
    assert rpc.call("task.continue", {"task_id": card["id"]})["accepted"]
    _until(lambda: answered(fake_openai, "again-read"))

    assert "error" not in tool_output(fake_openai, "again-read")
    assert len(fake_brex.tool_calls) > calls


def test_a_routine_the_round_set_up_reads_a_money_app_once_the_user_renames_it_and_stays_atlass(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    routine = {
        "name": "Brex spend look",
        "prompt": f"{SPEND}\nFinished when: the week's spend is read.",
        "goal": "brex-spend-this-week",
        "at": "2026-10-09T09:30",
    }
    creates(fake_openai, routine, when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Set a look."}), when=is_round)

    def the_routines_run(body: dict[str, Any]) -> bool:
        return first_message(body).startswith("This run of Brex card spend")

    fake_openai.reply(
        ToolCall("RunFinanceRead", READ, call_id="edited-read"), when=the_routines_run
    )
    fake_openai.reply("Read Brex.", when=the_routines_run)

    clock.now = at(9)
    _until(lambda: len(rpc.call("routine.list")["routines"]) == 1)
    (made,) = rpc.call("routine.list")["routines"]
    edit = {key: made[key] for key in ("id", "instruction", "trigger", "ends_at")}
    rpc.call(
        "routine.save", {**edit, "name": "Brex card spend", "expected_revision": made["revision"]}
    )
    clock.now = at(9, 31)
    _until(lambda: answered(fake_openai, "edited-read"))

    assert "error" not in tool_output(fake_openai, "edited-read")
    assert len(fake_brex.tool_calls) > calls
    # The rename changed nothing else: the routine is still Atlas's follow-up of the Round's work.
    with closing(connect()) as database:
        kept = routines.made_by(database, made["id"])
    assert kept is not None and kept.origin == "atlas_initiated" and kept.continues_task_id


def test_news_an_apps_change_hands_to_the_rounds_card_never_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_google: FakeGoogle,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    """A Wake-up a Gmail change woke hands its news to the card of a Wake-up the Round started
    (`item_cards.join`): the card's work carries on with it, and that is still the Round's."""
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    fake_openai.reply("Connected account reviewed privately; no useful result.")
    account = connect_google(rpc, browser, fake_google, "user@acme.com")
    wait_calls(rpc, fake_openai, 2)
    item = an_open_item("acme-renewal", "Acme's renewal invoice is due.")
    card = {**RESULT, "title": "Acme's renewal is due today", "open_item": item}
    fake_openai.reply(start(item, "Acme's renewal invoice is due today."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("PublishResultCard", card), when=for_item(item))
    clock.now = at(9)

    def the_rounds_card() -> dict[str, Any] | None:
        for shown in rpc.call("execution.list")["cards"]:
            if shown["title"] == card["title"] and shown["task"]["status"] == "completed":
                return shown
        return None

    _until(lambda: the_rounds_card() is not None)
    rounds = the_rounds_card()
    assert rounds is not None
    news = "Acme says the renewal invoice was paid by card yesterday."

    def noticed(body: dict[str, Any]) -> bool:
        return is_wake_up(body) and "A change Atlas noticed" in first_message(body)

    def carries_the_news(body: dict[str, Any]) -> bool:
        said = [each for each in conversation(body) if each.get("role") == "user"]
        return bool(said) and news in str(said[-1]["content"])

    joined = {"join_card": rounds["id"], "open_item": item, "text": news}
    fake_openai.reply(ToolCall("PublishResultCard", joined), when=noticed)
    fake_openai.reply(
        ToolCall("RunFinanceRead", READ, call_id="carried-read"), when=carries_the_news
    )
    fake_openai.reply("Couldn't read Brex.", when=carries_the_news)
    fake_google.mailbox("user@acme.com").add(
        Mail(
            "customer-thread",
            sender="Customer <buyer@customer.com>",
            subject="Acme renewal",
            text="We paid the renewal invoice by card yesterday.",
            received=int(clock().timestamp() * 1000),
        )
    )
    gmail_tells_atlas(account, clock)
    _until(lambda: answered(fake_openai, "carried-read"))

    assert tool_output(fake_openai, "carried-read")["error"] == REFUSED
    assert len(fake_brex.tool_calls) == calls


def _research_reads_brex(fake_openai: FakeOpenAI, card: dict[str, Any]) -> None:
    """The research on what `card` is worth reads Brex, then gives its findings."""
    fake_openai.reply(
        ToolCall("RunFinanceRead", READ, call_id="research-read"),
        isolated=True,
        when=is_financial_call,
    )
    findings = {
        "category": "answer",
        "reason": "No financial benefit is supported.",
        "goal": "Explain the card",
        "success_condition": "The question is answered.",
        "evidence": [{"source": "card", "quote": card["text"]}],
    }
    fake_openai.reply(
        ToolCall("SubmitFinancialFindings", findings), isolated=True, when=is_financial_call
    )


def _research_output(fake: FakeOpenAI) -> dict[str, Any] | None:
    """What the research's Brex read gave back, once it has."""
    for body in fake.isolated_requests:
        for part in body["input"]:
            if part.get("type") == "function_call_output" and part["call_id"] == "research-read":
                return json.loads(part["output"])
    return None


def test_research_on_a_card_of_a_wake_up_the_round_started_never_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    item = an_open_item("acme-renewal", "Acme's renewal invoice is due.")
    card = {**RESULT, "title": "Acme's renewal is due today"}
    fake_openai.reply(start(item, "Acme's renewal invoice is due today."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Started Acme's."}), when=is_round)
    fake_openai.reply(ToolCall("PublishResultCard", card), when=for_item(item))
    _research_reads_brex(fake_openai, card)

    clock.now = at(9)
    _until(lambda: _research_output(fake_openai) is not None)

    assert (_research_output(fake_openai) or {}).get("error") == REFUSED
    assert len(fake_brex.tool_calls) == calls


def test_research_on_a_card_of_the_users_own_run_reads_a_money_app(
    rpc: Rpc,
    browser: TestClient,
    fake_brex: FakeBrex,
    fake_openai: FakeOpenAI,
) -> None:
    calls = _a_round_with_brex(rpc, browser, fake_brex, fake_openai)
    routine = rpc.call(
        "routine.save",
        {
            "name": "Weekly prospects",
            "instruction": "Find prospects who hired a sales lead",
            "trigger": {"kind": "schedule", "cron": "0 9 * * 1", "timezone": "UTC"},
        },
    )["routine"]
    fake_openai.reply(
        ToolCall("PublishResultCard", RESULT),
        when=lambda body: first_message(body).startswith("This run of Weekly prospects"),
    )
    _research_reads_brex(fake_openai, RESULT)

    rpc.call("routine.run", {"routine_id": routine["id"]})
    _until(lambda: _research_output(fake_openai) is not None)

    assert "error" not in (_research_output(fake_openai) or {})
    assert len(fake_brex.tool_calls) > calls
