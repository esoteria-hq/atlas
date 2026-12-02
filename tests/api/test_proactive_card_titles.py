"""Atlas's own card words carry no dollar figure its evidence doesn't, as approval cards don't."""

import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.api.event_routine_cases import warm
from tests.api.model_calls import wait_calls
from tests.api.open_item_cards import an_open_item
from tests.api.rpc import Rpc
from tests.api.test_slack_events import deliver, payload
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_slack import FakeSlack
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"observe_sources": True}


def result(title: str, text: str, item: str) -> ToolCall:
    return ToolCall(
        "PublishResultCard",
        {
            "title": title,
            "text": text,
            "category": "grow",
            "reason": "Advances the PO.",
            "open_item": item,
        },
    )


def test_a_result_with_an_invented_dollar_figure_is_refused_and_its_title_not_kept(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    item = an_open_item()
    fake_openai.reply(result("Invoice ready", "The approved $48k PO is ready to invoice.", item))
    fake_openai.reply(
        result("Invoice for the $48k PO", "The approved PO is ready to invoice.", item)
    )
    fake_openai.reply(result("Invoice ready", "The approved PO is ready to invoice.", item))
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Figures")).status_code == 202
    wait_calls(rpc, fake_openai, before + 3)
    refused = [
        json.loads(part["output"])
        for part in fake_openai.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "dollar" in refused[-2]["error"]
    assert "heading" in refused[-1]["error"]
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["communication"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["communication"] == "The approved PO is ready to invoice."
    assert cards[0]["title"] == "Invoice ready"


def asked(question: str, **more: str) -> ToolCall:
    return ToolCall(
        "AskUserQuestion",
        {
            "open_item": an_open_item(),
            "questions": [{"question": question, "options": ["Yes", "Wait"]}],
            **more,
        },
    )


def needing_you(rpc: Rpc) -> dict[str, Any]:
    deadline = time.monotonic() + HANG_GUARD
    while not (
        cards := [card for card in rpc.call("execution.list")["cards"] if card["needs_you"]]
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    (card,) = cards
    return card


def test_a_question_titles_its_card(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    fake_openai.reply(asked("Should I invoice the PO today?"))
    assert deliver(browser, clock, payload("Question")).status_code == 202
    assert needing_you(rpc)["title"] == "Should I invoice the PO today?"


def test_a_question_that_cant_be_a_heading_needs_one_before_it_shows(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    fake_openai.reply(asked("Should I invoice the $48k PO today?"))
    fake_openai.reply(asked("Should I invoice the $48k PO today?", heading="Invoice the PO today?"))
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Question")).status_code == 202
    card = needing_you(rpc)
    assert card["title"] == "Invoice the PO today?"
    refused = [
        json.loads(part["output"])
        for part in fake_openai.requests[before + 1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "heading" in refused[-1]["error"]


def test_a_card_waiting_on_a_draft_takes_the_drafts_heading(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    fake_openai.reply(
        ToolCall(
            "slack_send",
            {
                "channel": "C0DEAL",
                "text": "The current data is in; I'll share the numbers in an hour.",
                "heading": "Tell the deal channel the numbers are coming",
            },
        )
    )
    fake_openai.reply("Drafted.")
    assert deliver(browser, clock, payload("Draft")).status_code == 202
    assert needing_you(rpc)["title"] == "Tell the deal channel the numbers are coming"


def test_a_result_titled_by_what_woke_it_is_refused(
    rpc: Rpc,
    browser: TestClient,
    fake_slack: FakeSlack,
    fake_openai: FakeOpenAI,
    clock: MovableClock,
) -> None:
    warm(rpc, browser, fake_slack, fake_openai, clock)
    item = an_open_item()
    fake_openai.reply(result("A Slack conversation moved", "The PO is ready to invoice.", item))
    fake_openai.reply(result("PO ready to invoice", "The PO is ready to invoice.", item))
    before = len(fake_openai.requests)
    assert deliver(browser, clock, payload("Placeholder")).status_code == 202
    wait_calls(rpc, fake_openai, before + 2)
    refused = [
        json.loads(part["output"])
        for part in fake_openai.requests[before + 1]["input"]
        if part.get("type") == "function_call_output"
    ]
    assert "woke" in refused[-1]["error"]
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or not cards[0]["communication"]:
        assert time.monotonic() < deadline
        time.sleep(0.02)
    assert cards[0]["title"] == "PO ready to invoice"
