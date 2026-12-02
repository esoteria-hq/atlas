"""An Open item never stops by itself: one made with no Next check waits for news, still followed,
and the user's Resume holds (verified 2026-11-11, runs 2026-11-11-08-14-21-20 and
2026-11-11-08-07-09-37529: both read "stopped (The owning goal was stopped.)" within a second)."""

import time
from contextlib import closing

from fastapi.testclient import TestClient

from atlas import paths
from atlas.store.db import connect
from tests.api.atlas_card_results import RESULT
from tests.api.open_item_cards import added_item, on_its_item
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_cards_belong_to_open_items import wake_up
from tests.api.test_linear_events import ambient
from tests.api.test_one_card_per_item import a_card_on_its_item
from tests.api.test_ws_linear import client as client
from tests.api.test_ws_linear import linear as linear
from tests.api.tracked_items import TRACKED
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.waits import HANG_GUARD


def tracking(rpc: Rpc, card: str) -> str | None:
    return rpc.call("execution.get", {"task_id": card})["card"]["tracking"]


def held(rpc: Rpc, card: str, state: str) -> None:
    """The card's item is tracked as `state`, and still is after the engine's upkeep has passed
    over it more than once."""
    deadline = time.monotonic() + HANG_GUARD
    while tracking(rpc, card) != state:
        assert time.monotonic() < deadline, tracking(rpc, card)
        time.sleep(0.02)
    time.sleep(0.7)
    assert tracking(rpc, card) == state


def a_card_on_an_item_with_no_next_check(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> str:
    ambient(rpc, browser)
    waiting = {**TRACKED, "check_at": None, "check_reason": "waiting for the customer's word"}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(waiting)))
    fake_openai.reply(ToolCall("PublishResultCard", on_its_item(RESULT)))
    card = wake_up(rpc, browser, "one", time.time())
    assert added_item(fake_openai.requests[-1])
    return card["id"]


def test_an_item_made_with_no_next_check_stays_followed(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card = a_card_on_an_item_with_no_next_check(rpc, browser, fake_openai)
    held(rpc, card, "active")


def test_resume_holds_on_an_item_made_with_no_next_check(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card = a_card_on_an_item_with_no_next_check(rpc, browser, fake_openai)
    rpc.call("execution.attention", {"task_id": card, "action": "stop_tracking"})
    fake_openai.reply("Nothing new yet.", when=lambda r: "The user resumed" in str(r))
    rpc.call("execution.attention", {"task_id": card, "action": "resume_tracking"})
    held(rpc, card, "active")


def test_resume_holds_on_an_item_the_user_paused(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    card, _ = a_card_on_its_item(rpc, browser, fake_openai)
    rpc.call("execution.attention", {"task_id": card, "action": "pause_tracking"})
    held(rpc, card, "paused")

    fake_openai.reply("Nothing new yet.", when=lambda r: "The user resumed" in str(r))
    rpc.call("execution.attention", {"task_id": card, "action": "resume_tracking"})
    held(rpc, card, "active")


def test_an_item_written_from_chat_with_no_next_check_stays_followed(
    rpc: Rpc, fake_openai: FakeOpenAI
) -> None:
    """Live 2026-11-11 (PR #293's runs): "Keep an eye on PR #512" made an item with no Next check
    that read "Tracking: stopped (The owning goal was stopped.)" a second later."""
    session = rpc.call("session.create")["session_id"]
    waiting = {**TRACKED, "check_at": None, "check_reason": "waiting for the merge email"}
    perform(fake_openai, rpc, session, waiting)

    time.sleep(0.7)

    assert "- Tracking: active" in paths.open_items_file().read_text()


def test_resume_on_an_item_whose_goal_ended_looks_at_it_again(
    rpc: Rpc, browser: TestClient, fake_openai: FakeOpenAI
) -> None:
    """The user's Resume is their word to follow it again, past the end date its goal had."""
    card, item = a_card_on_its_item(rpc, browser, fake_openai)
    with closing(connect()) as database, database:
        database.execute(
            "UPDATE open_items SET check_ends_at=? WHERE id=?", (time.time() - 60, item)
        )
    held(rpc, card, "paused")

    resumed = "The user resumed"
    fake_openai.reply("Nothing new yet.", when=lambda r: resumed in str(r))
    rpc.call("execution.attention", {"task_id": card, "action": "resume_tracking"})

    deadline = time.monotonic() + HANG_GUARD
    while not any(resumed in str(request) for request in fake_openai.requests):
        assert time.monotonic() < deadline, "Resume left the item followed with nothing to run"
        time.sleep(0.05)
    held(rpc, card, "active")
