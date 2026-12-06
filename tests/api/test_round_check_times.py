"""A round hands an Open item that needs work now to a Wake-up, never to the item's check."""

import json
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from atlas import config
from atlas.store import open_items
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_steps import into_an_ask_box, perform
from tests.api.open_item_writes import file_call, to_the_minute
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, prompt_sent
from tests.fakes.side_calls import is_coordinator_call
from tests.waits import HANG_GUARD


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, 9, hour, minute, tzinfo=UTC)


def is_round(body: dict[str, Any]) -> bool:
    return "# Doing rounds" in prompt_sent(body)


def is_check(body: dict[str, Any]) -> bool:
    return "This run follows up Open item" in str(body["input"]) and not is_round(body)


def wait_until(holds: Callable[[], bool]) -> None:
    deadline = time.monotonic() + HANG_GUARD
    while not holds():
        assert time.monotonic() < deadline, "the engine never got there"
        time.sleep(0.02)


def round_outputs(fake: FakeOpenAI) -> list[Any]:
    last = [body for body in fake.requests if is_round(body)][-1]
    return [
        json.loads(part["output"])
        for part in last["input"]
        if part.get("type") == "function_call_output"
    ]


def answered(fake: FakeOpenAI) -> int:
    return len(round_outputs(fake)) if any(map(is_round, fake.requests)) else 0


def tracked(fake: FakeOpenAI, rpc: Rpc, clock: MovableClock) -> str:
    session = rpc.call("session.create")["session_id"]
    item = {
        "action": "add",
        "goal_key": "acme-po",
        "text": "Pricing sent to Acme; their PO is owed.",
        "done_when": "Acme's PO has arrived.",
        "next": "Chase the PO.",
        "waiting_on": "them",
        "check_at": (clock() + timedelta(days=20)).timestamp(),
        "evidence": "The user asked to track Acme's PO.",
    }
    tracking = str(perform(fake, rpc, session, item)["item"]["id"])
    into_an_ask_box(session)
    return tracking


def check_set(item: str, when: object) -> ToolCall:
    edit = {
        "action": "edit",
        "id": item,
        "expected_revision": 1,
        "check_at": when,
        "evidence": "Acme's reply is three days overdue.",
    }
    return ToolCall("UpdateOpenItems", file_call(edit))


def check_at(item: str) -> float | None:
    with closing(connect()) as database:
        found = open_items.get(database, item)
    assert found is not None
    return found.check_at


@pytest.mark.parametrize("when", ["now", "an hour ago"])
def test_a_round_setting_an_items_check_to_now_is_told_to_start_a_wake_up_instead(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, when: str
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, clock)
    before = check_at(item)
    passed = to_the_minute(at(8).timestamp())
    fake_openai.reply(check_set(item, "now" if when == "now" else passed), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's PO is late."}), when=is_round)

    clock.now = at(9)

    wait_until(lambda: answered(fake_openai) >= 1)
    refused = round_outputs(fake_openai)[0]
    assert "StartWakeUp" in refused["error"] and "Wake-up" in refused["error"]
    assert check_at(item) == before
    round_request = next(body for body in fake_openai.requests if is_round(body))
    [schema] = [t for t in round_request["tools"] if t.get("name") == "UpdateOpenItems"]
    assert "StartWakeUp" in schema["description"]
    time.sleep(0.5)
    assert not any(map(is_check, fake_openai.requests))


def test_a_check_a_round_sets_for_later_is_kept_and_runs_as_the_items_check_at_its_time(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    item = tracked(fake_openai, rpc, clock)
    later = to_the_minute(at(9, 30).timestamp())
    fake_openai.reply(check_set(item, later), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Acme's check at 09:30."}), when=is_round)
    card = {**RESULT, "title": "Acme's PO is three days late"}
    fake_openai.reply(ToolCall("PublishResultCard", card), when=is_check)
    fake_openai.reply("Drafted the chase.", when=is_check)

    clock.now = at(9)
    wait_until(lambda: answered(fake_openai) >= 1)
    kept = round_outputs(fake_openai)[0]
    assert kept["item"]["check_at"] == later
    assert check_at(item) == later

    clock.now = at(9, 30)

    wait_until(
        lambda: any(c["title"] == card["title"] for c in rpc.call("execution.list")["cards"])
    )
    assert any(map(is_check, fake_openai.requests))
    assert not any(map(is_coordinator_call, fake_openai.side_requests))
