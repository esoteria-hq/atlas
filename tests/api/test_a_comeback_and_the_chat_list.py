"""A Comeback that showed the user nothing is no activity and no reply in its chat
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from datetime import timedelta
from typing import Any

import pytest

from atlas import config
from atlas.api import page_changes
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    done,
    ended,
    is_comeback,
    move_check,
    says,
    turn_of,
    wait_until,
    wake_up_at_work_on,
)
from tests.api.rpc import Rpc
from tests.api.test_when_a_comeback_starts import one_place
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.holds import Hold
from tests.waits import quiet_for, until


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


@pytest.fixture
def app_options() -> dict[str, Any]:
    return {"run_briefs": False, "own_work": {"page_changes"}}


def _pages_named(rpc: Rpc) -> set[str]:
    return {
        page
        for event in rpc.received()
        if event["type"] == "pages.changed"
        for page in event["payload"]["pages"]
    }


def test_a_comeback_that_spoke_names_the_chat_list_changed(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    assert until(lambda: "chats" in _pages_named(rpc))
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    clock.now = at(8, 30)
    assert until(lambda: "chats" in _pages_named(rpc))
    speaking = Hold()
    fake_openai.reply(speaking, says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    speaking.wait_reached()
    assert quiet_for(2 * page_changes.LOOK_EVERY, lambda: "chats" in _pages_named(rpc))
    speaking.release()
    wait_until(lambda: ended(item))
    clock.now += timedelta(seconds=page_changes.CHATS_EVERY)

    assert until(lambda: "chats" in _pages_named(rpc))


def _listed(rpc: Rpc) -> list[tuple[str, float, float | None]]:
    return [
        (s["id"], s["last_activity_at"], s["last_reply_at"])
        for s in rpc.call("session.list")["sessions"]
    ]


def _two_chats(fake: FakeOpenAI, rpc: Rpc, clock: MovableClock) -> tuple[str, str]:
    hotels, item = chat_with_item(fake, rpc, at(9).timestamp())
    clock.now = at(8, 30)
    later = rpc.call("session.create")["session_id"]
    fake.reply(says("Here's the Q3 plan."))
    rpc.submit(later, "Draft the Q3 plan.")
    return hotels, item


@pytest.mark.parametrize("ending", ["silent", "failed"])
def test_a_comeback_that_showed_nothing_leaves_the_chat_list_as_it_was(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, ending: str
) -> None:
    config.save_rep_timezone("UTC")
    _, item = _two_chats(fake_openai, rpc, clock)
    before = _listed(rpc)
    if ending == "failed":
        fake_openai.fail(400, "invalid_request_error", when=is_comeback)
    else:
        fake_openai.reply("Nothing new on either hotel.", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert _listed(rpc) == before


def test_a_comeback_let_go_leaves_the_chat_list_as_it_was(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    _, item = _two_chats(fake_openai, rpc, clock)
    holder = wake_up_at_work_on(item)
    before = _listed(rpc)

    clock.now = at(9, 5)
    wait_until(lambda: turn_of(item) is not None)
    move_check(item, at(12).timestamp())
    done(holder)
    wait_until(lambda: ended(item))

    let_go = turn_of(item)
    assert let_go is not None and let_go.status == "stopped"
    assert _listed(rpc) == before


def test_a_comebacks_words_after_its_message_are_no_reply(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hotels, item = _two_chats(fake_openai, rpc, clock)
    noting = Hold()
    told = {"content": "The Harbour dropped to €180.", "end_turn": False}
    fake_openai.reply(ToolCall("SendToUser", told), when=is_comeback)
    fake_openai.reply(noting, "I'll look at the Alfama tomorrow.", when=is_comeback)

    clock.now = at(9, 5)
    noting.wait_reached()
    clock.now = at(9, 10)
    noting.release()
    wait_until(lambda: ended(item))

    [replied] = [
        s["last_reply_at"] for s in rpc.call("session.list")["sessions"] if s["id"] == hotels
    ]
    assert replied == at(9, 5).timestamp()


def test_a_comeback_that_spoke_moves_its_chat_up(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hotels, item = _two_chats(fake_openai, rpc, clock)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    listed: list[Any] = _listed(rpc)
    assert listed[0][0] == hotels and listed[0][1] >= at(9, 5).timestamp()


def _activity(rpc: Rpc, session: str) -> float:
    listed = rpc.call("session.list")["sessions"]
    [found] = [s["last_activity_at"] for s in listed if s["id"] == session]
    return found


def test_a_comeback_waiting_or_at_work_is_no_activity_until_it_shows_something(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hotels, item = _two_chats(fake_openai, rpc, clock)
    before = _activity(rpc, hotels)
    taken = one_place(rpc, fake_openai, clock)
    looking = Hold()
    fake_openai.reply(looking, ToolCall("SearchPastChats", {"query": "Harbour"}), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9)
    wait_until(lambda: turn_of(item) is not None)
    assert _activity(rpc, hotels) == before
    taken.release()
    looking.wait_reached()
    assert _activity(rpc, hotels) == before
    looking.release()

    wait_until(lambda: ended(item))
    assert _activity(rpc, hotels) > before
