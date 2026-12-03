"""The hourly tidy-up's model pass, through the engine (.scratch/proactivity/spec.md): once an hour,
with a card on Home, one run reads every card with its Open item; here it withdraws the card whose
issue is over, saying why, and closes its item into CLOSED_ITEMS.md. It makes no card."""

import time
from contextlib import closing
from datetime import timedelta
from typing import Any

import pytest

from atlas import paths
from atlas.store import execution_attention, open_items
from atlas.store.db import connect
from tests.api.rpc import Rpc
from tests.api.test_ws_auto_review_app_writes import MOVE
from tests.api.test_ws_auto_review_app_writes import copper as copper
from tests.api.tidy_ups import a_card_on_its_item, tidying
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.fake_rest_vendor import FakeRestVendor
from tests.waits import HANG_GUARD


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def test_the_tidy_up_withdraws_a_card_whose_issue_is_over_and_closes_its_item(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    card, item = a_card_on_its_item(clock)
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems",
            {"action": "withdraw_card", "id": item, "card": card, "reason": "PR #94 was merged."},
        ),
        when=lambda request: "hourly tidy-up" in str(request.get("input")),
    )
    fake_openai.reply(
        ToolCall(
            "UpdateOpenItems", {"action": "close", "id": item, "why": "done", "evidence": "Merged."}
        ),
        when=lambda request: "hourly tidy-up" in str(request.get("input")),
    )
    fake_openai.reply(
        "Withdrew the merged PR's card.",
        when=lambda request: "hourly tidy-up" in str(request.get("input")),
    )

    clock.now += timedelta(hours=1, minutes=1)

    deadline = time.monotonic() + HANG_GUARD
    while True:
        with closing(connect()) as database:
            dismissed = execution_attention.find(database, card).dismissed
            found = open_items.get(database, item)
        if dismissed and found is not None and found.status == "fulfilled":
            break
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert f"(id: {item})" in paths.closed_items_file().read_text()
    assert rpc.call("execution.list")["cards"] == []
    tidying = [r for r in fake_openai.requests if "hourly tidy-up" in str(r.get("input"))]
    assert tidying and "PR #94 waits on its review" in str(tidying[0]["input"])


def test_the_tidy_up_reads_and_changes_nothing_outside_open_items(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    a_card_on_its_item(clock)
    fake_openai.reply(
        ToolCall("SendEmail", {"to": ["sasha@example.com"], "subject": "PR", "body": "Merged?"}),
        when=tidying,
    )
    fake_openai.reply("Nothing to tidy.", when=tidying)

    clock.now += timedelta(hours=1, minutes=1)

    deadline = time.monotonic() + HANG_GUARD
    while not (outputs := tool_outputs(fake_openai)):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert "'SendEmail' does not exist" in outputs[0]


def test_the_tidy_up_leaves_faded_results_alone(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    a_card_on_its_item(clock)
    clock.now += timedelta(days=4)
    clock.now += timedelta(hours=1, minutes=1)
    fake_openai.reply("Listed.")
    rpc.call("execution.list")

    time.sleep(1)
    assert not [r for r in fake_openai.requests if "hourly tidy-up" in str(r.get("input"))]


def tool_outputs(fake_openai: FakeOpenAI) -> list[str]:
    return [
        str(part["output"])
        for request in fake_openai.requests
        if tidying(request)
        for part in request.get("input", [])
        if part.get("type") == "function_call_output"
    ]


def test_the_tidy_up_changes_nothing_in_the_users_apps(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, copper: FakeRestVendor
) -> None:
    a_card_on_its_item(clock)
    fake_openai.reply(ToolCall("RunAppAction", MOVE), when=tidying)
    fake_openai.reply("Nothing to tidy.", when=tidying)

    clock.now += timedelta(hours=1, minutes=1)

    deadline = time.monotonic() + HANG_GUARD
    while not (outputs := tool_outputs(fake_openai)):
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert "The tidy-up only reads the user's apps" in outputs[0]
    assert not [call for call in copper.calls if call.method == "updateOpportunity"]
