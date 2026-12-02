"""A card can set its own moment (.scratch/card-lifecycle/spec.md, "A card's end time"), through the
engine with a fake model and a fake clock: the run that makes a card of Atlas's own work says it is
useful only until a moment, with why; OPEN_ITEMS.md's Live card line shows when and why, and the
card leaves within minutes of that moment as gone unanswered, its item still open. A moment
already past is refused for the run to decide again."""

import json
import time
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from atlas import config, paths
from atlas.api.card_endings import EVERY
from atlas.store import open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item
from tests.api.open_item_writes import file_call
from tests.api.rpc import Json, Rpc
from tests.api.test_linear_events import ambient, body, post
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD

# The test clock's 15:00 UTC on 9 October is 11:00 in New York; Kush's call is at 13:00 there.
CALL = datetime(2026, 10, 9, 17, 0, tzinfo=UTC)
ASKED = {"questions": [{"question": "Send Kush the agenda?", "options": ["Yes", "No"]}]}
WHY = "before Kush's 1 pm call"


@pytest.fixture
def linear_clock(clock: MovableClock) -> MovableClock:
    return clock


@pytest.fixture(autouse=True)
def in_new_york() -> None:
    config.save_rep_timezone("America/New_York")


def listed(rpc: Rpc) -> list[str]:
    return [card["id"] for card in rpc.call("execution.list")["cards"]]


def asked_card(rpc: Rpc) -> Json:
    deadline = time.monotonic() + HANG_GUARD
    while not (waiting := [c for c in rpc.call("execution.list")["cards"] if c["needs_you"]]):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    return waiting[0]


def live_card(item: str) -> str:
    block = paths.open_items_file().read_text().split(f"(id: {item})", 1)[1]
    return next(line for line in block.splitlines() if line.startswith("- Live card: "))


def test_a_question_useful_until_a_moment_leaves_at_that_moment(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion",
            lambda request: {
                **ASKED,
                "open_item": added_item(request),
                "useful_until": "2026-10-09T13:00",
                "useful_until_why": WHY,
            },
        )
    )
    assert post(browser, body(when=clock.now.timestamp()), delivery="ask").status_code == 200
    card = asked_card(rpc)["id"]
    item = added_item(fake_openai.requests[-1])
    assert live_card(item) == (f"- Live card: {card} (question, expires 2026-10-09 13:00: {WHY})")

    clock.now = CALL - timedelta(minutes=1)
    time.sleep(1)
    assert card in listed(rpc)

    clock.now = CALL + timedelta(seconds=EVERY)
    deadline = time.monotonic() + HANG_GUARD
    while card in listed(rpc):
        assert time.monotonic() < deadline, "the card is still on Home"
        time.sleep(0.05)
    after = rpc.call("execution.get", {"task_id": card})["card"]
    assert after["dismissed"] is True
    assert "went unanswered" in after["withdrawn_reason"]
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None and found.status == "open"


def test_a_result_useful_until_a_moment_fades_then(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    fake_openai.reply(
        ToolCall(
            "PublishResultCard",
            lambda request: {
                **RESULT,
                "open_item": added_item(request),
                "useful_until": "2026-10-09T13:00-04:00",
                "useful_until_why": WHY,
            },
        )
    )
    assert post(browser, body(when=clock.now.timestamp()), delivery="one").status_code == 200
    deadline = time.monotonic() + HANG_GUARD
    while not (cards := rpc.call("execution.list")["cards"]) or cards[0]["task"]["status"] != (
        "completed"
    ):
        assert time.monotonic() < deadline
        time.sleep(0.02)
    card = cards[0]["id"]

    clock.now = CALL - timedelta(minutes=1)
    assert listed(rpc) == [card]
    clock.now = CALL
    assert listed(rpc) == []
    assert "result:" + card in {record["id"] for record in rpc.call("trail.list")["records"]}


def test_a_moment_already_past_is_refused_and_the_run_decides_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    ambient(rpc, browser)
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(TRACKED)))
    late = {"useful_until": "2026-10-09T10:00", "useful_until_why": "before the 10 am standup"}
    fake_openai.reply(
        ToolCall(
            "AskUserQuestion", lambda request: {**ASKED, **late, "open_item": added_item(request)}
        )
    )
    fake_openai.reply(
        ToolCall("AskUserQuestion", lambda request: {**ASKED, "open_item": added_item(request)})
    )
    start = len(fake_openai.requests)
    assert post(browser, body(when=clock.now.timestamp()), delivery="ask").status_code == 200
    card = asked_card(rpc)["id"]
    errors = [
        json.loads(part["output"]).get("error", "")
        for request in fake_openai.requests[start:]
        for part in request.get("input", [])
        if part.get("type") == "function_call_output"
    ]
    assert any("already passed (it is 2026-10-09 11:00" in error for error in errors)
    item = added_item(fake_openai.requests[-1])
    assert live_card(item).endswith("the end of the user's working day)")
    assert card in listed(rpc)
