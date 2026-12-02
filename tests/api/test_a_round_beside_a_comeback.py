"""The Round beside a Comeback starts nothing twice: a Round that starts a Wake-up for a chat's
item while that item's Comeback runs is told it waits, and nothing starts until the Comeback
ends; then the Round's Wake-up runs once, and the item's check came back once
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md, spec G8;
docs/adr/2026-11-05-the-round-starts-wake-ups.md)."""

from typing import Any

import pytest

from atlas import config
from tests.api.comeback_chats import chat_with_item, check_rows, ended, is_comeback, says
from tests.api.proactive_cases_rounds import rounds_ended
from tests.api.rpc import Rpc
from tests.api.test_round_starts_wake_ups import at, for_item, is_round, outputs, start, wait_until
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, Hold, ToolCall
from tests.waits import quiet_for


@pytest.fixture(autouse=True)
def a_standing_check() -> None:
    """A round goes over standing checks; give it one, so these rounds have something to do."""
    from atlas.store import heartbeat_file

    heartbeat_file.add("Watch for any charge over $100")


@pytest.fixture
def clock() -> MovableClock:
    # Night in UTC, so the engine's first pass has no round to do.
    return MovableClock(at(3))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"rounds", "tidy_up"}}


def test_a_round_beside_a_running_comeback_starts_nothing_twice(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = chat_with_item(fake_openai, rpc, at(9, 30).timestamp())
    coming_back = Hold()
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "Nothing new."}), when=is_round)
    fake_openai.reply(coming_back, says("The Harbour is still €210."), when=is_comeback)
    fake_openai.reply(start(item, "The Harbour's rate may have moved."), when=is_round)
    fake_openai.reply(ToolCall("WriteRoundNote", {"note": "The hotel is in hand."}), when=is_round)
    fake_openai.reply("The rate is unchanged.", when=for_item(item))

    clock.now = at(9)
    wait_until(lambda: any(is_round(body) for body in fake_openai.requests) and rounds_ended())
    clock.now = at(9, 30)
    coming_back.wait_reached()
    try:
        clock.now = at(10)
        wait_until(lambda: len([body for body in fake_openai.requests if is_round(body)]) >= 3)
        [held] = outputs(fake_openai)[:1]
        assert held["started"] is True and "starts once it ends" in held["waits"]
        assert quiet_for(0.75, lambda: any(for_item(item)(b) for b in fake_openai.requests))
    finally:
        coming_back.release()

    wait_until(lambda: ended(item))
    wait_until(lambda: any(for_item(item)(body) for body in fake_openai.requests))
    assert quiet_for(0.75, lambda: len([b for b in fake_openai.requests if for_item(item)(b)]) > 1)
    assert len(check_rows(item)) == 1
