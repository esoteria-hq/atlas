"""Which due checks of the user's chats come back, and how many at once: two items of one chat take
one turn at a time there, the first told of the other; two chats each get their own; an item
paused, stopped or closed brings nothing, and one whose goal's end date passed ends with its
deadline card as before, with no Comeback
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
from contextlib import closing
from typing import Any

import pytest

from atlas import config
from atlas.store.db import connect
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    check_rows,
    ended,
    is_comeback,
    item_now,
    says,
    turn_of,
    wait_until,
)
from tests.api.open_item_steps import perform
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, task_note
from tests.fakes.holds import Hold
from tests.waits import quiet_for


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _dinner(fake: FakeOpenAI, rpc: Rpc, session: str) -> str:
    """A second item the chat opened, due with the hotel's."""
    dinner = {
        "action": "add",
        "goal_key": "lisbon-dinner",
        "text": "The user wants a table for four in Alfama on Saturday.",
        "done_when": "A table is booked.",
        "waiting_on": "user",
        "check_at": at(9).timestamp(),
        "check_reason": "the restaurant opens bookings at nine",
        "evidence": "The user asked for a dinner table.",
    }
    return str(perform(fake, rpc, session, dinner)["item"]["id"])


def _comebacks(fake: FakeOpenAI) -> list[dict[str, Any]]:
    return [body for body in fake.requests if is_comeback(body)]


def test_two_items_of_one_chat_due_together_come_back_one_turn_at_a_time(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, hotel = chat_with_item(fake_openai, rpc, at(9).timestamp())
    dinner = _dinner(fake_openai, rpc, session)
    stall = Hold()
    fake_openai.reply(
        stall, says("The Harbour dropped to €180; Alfama tables open today."), when=is_comeback
    )
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    stall.wait_reached()
    rows = check_rows(hotel) + check_rows(dinner)
    assert quiet_for(0.75, lambda: len(check_rows(hotel) + check_rows(dinner)) > 1)
    [(_, first)] = rows
    first_item, second_item = (hotel, dinner) if check_rows(hotel) else (dinner, hotel)
    [request] = _comebacks(fake_openai)
    assert f"Open item {first_item} from this chat has come due" in json.dumps(request["input"])
    assert f"Other open items this chat opened: {second_item} (“" in task_note(request)
    stall.release()

    wait_until(lambda: ended(first_item) and ended(second_item))
    one, two = turn_of(first_item), turn_of(second_item)
    assert one is not None and two is not None
    assert one.id == first and (one.session_id, two.session_id) == (session, session)
    assert two.created_at >= one.updated_at
    assert len(_comebacks(fake_openai)) == 2


def test_items_of_two_chats_due_together_come_back_in_each(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    hotels, hotel = chat_with_item(fake_openai, rpc, at(9).timestamp())
    dinners = rpc.call("session.create")["session_id"]
    dinner = _dinner(fake_openai, rpc, dinners)
    fake_openai.reply("", when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(hotel) and ended(dinner))

    one, two = turn_of(hotel), turn_of(dinner)
    assert one is not None and two is not None
    assert (one.session_id, two.session_id) == (hotels, dinners)
    assert (one.trigger, two.trigger) == ("chat", "chat")


@pytest.mark.parametrize(
    "change",
    [
        {"action": "edit", "monitoring": "paused", "inactive_reason": "The user said wait."},
        {"action": "edit", "monitoring": "stopped", "inactive_reason": "The user said stop."},
        {"action": "resolve", "resolution": "dropped"},
    ],
    ids=["paused", "stopped", "closed"],
)
def test_an_item_paused_stopped_or_closed_brings_nothing_back(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, change: dict[str, Any]
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    perform(fake_openai, rpc, session, {**change, "id": item, "evidence": "The user said so."})
    before = rpc.call("session.history", {"session_id": session})["messages"]

    clock.now = at(9, 5)
    assert quiet_for(0.75, lambda: check_rows(item) or _comebacks(fake_openai))
    assert rpc.call("session.history", {"session_id": session})["messages"] == before


def test_an_item_whose_goal_ended_ends_with_its_deadline_card_not_a_comeback(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = rpc.call("session.history", {"session_id": session})["messages"]
    with closing(connect()) as database:
        database.execute(
            "UPDATE open_items SET check_ends_at=? WHERE id=?", (at(8, 30).timestamp(), item)
        )
        database.commit()

    clock.now = at(9, 5)
    wait_until(lambda: item_now(item).monitoring == "paused")

    assert item_now(item).check_at is None
    [card] = [c for c in rpc.call("execution.list")["cards"] if c["open_item_id"] == item]
    assert "its deadline passed" in str(card)
    assert quiet_for(0.75, lambda: check_rows(item) or _comebacks(fake_openai))
    assert rpc.call("session.history", {"session_id": session})["messages"] == before
