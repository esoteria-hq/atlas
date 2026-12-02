"""A reply a Comeback started says, in the chat's history, what Atlas came back for: the Open item
whose due check it was, by id and in its words, and when Atlas looks at it next, while the item is
still followed and that check is ahead and no later Comeback of it shows; an ordinary reply says
none of it (docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import sqlite3
from typing import Any

import pytest

from atlas import config
from atlas.store import task_openings, tasks
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    ended,
    is_comeback,
    item_now,
    says,
    turn_of,
    wait_until,
)
from tests.api.open_item_steps import perform
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.api.test_when_a_comeback_starts import one_place, turns_in
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall
from tests.fakes.holds import Hold

ITEM = "The user is choosing between the Harbour and the Alfama hotel in Lisbon."
FLIGHT = "The user is choosing a flight to Lisbon."
ASKED = "Does the Alfama have a bar?"


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _replies(rpc: Rpc, session: str) -> list[dict[str, Any] | None]:
    return [
        message.get("comeback")
        for message in rpc.call("session.history", {"session_id": session})["messages"]
        if message["role"] == "atlas"
    ]


def _check_again(item: str, hour: int) -> ToolCall:
    later = {
        "action": "edit",
        "id": item,
        "check_at": at(hour).timestamp(),
        "check_reason": "the Harbour's rate changes again",
        "evidence": "Looked again; the Harbour dropped.",
    }
    return ToolCall("UpdateOpenItems", file_call(later))


def test_a_comebacks_message_carries_its_item_and_next_check(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert item_now(item).check_at == at(15).timestamp()
    assert _replies(rpc, session) == [
        None,
        {"item_id": item, "item": ITEM, "next_check_at": at(15).timestamp()},
    ]


def test_a_comeback_that_closed_its_item_carries_no_next_check(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    closed = {"action": "resolve", "id": item, "evidence": "The Harbour is booked."}
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(closed)), when=is_comeback)
    fake_openai.reply(says("The Harbour confirmed your booking."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert item_now(item).status == "fulfilled"
    assert _replies(rpc, session) == [None, {"item_id": item, "item": ITEM, "next_check_at": None}]


def test_a_comeback_going_now_says_so_in_the_chats_snapshot(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """A chat opened while its Comeback runs shows that run as a reply of its own, under the id
    its hidden wake gives it in the history, not as more of the reply before it."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    asked = rpc.call("session.resume", {"session_id": session})
    looking = Hold()
    fake_openai.reply(looking, ToolCall("SearchPastChats", {"query": "Harbour"}), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)

    clock.now = at(9, 5)
    looking.wait_reached()
    going = rpc.call("session.resume", {"session_id": session})["inflight"]
    looking.release()
    wait_until(lambda: ended(item))

    assert asked["inflight"] is None
    turn = turn_of(item)
    assert turn is not None
    [*_, comeback] = rpc.call("session.history", {"session_id": session})["messages"]
    assert going["comeback"] == {
        "reply_id": turn.message_id,
        "at": comeback["created_at"],
        "item_id": item,
        "item": ITEM,
        "next_check_at": None,
    }
    assert comeback["id"] == turn.message_id


def test_only_the_items_newest_comeback_carries_its_next_check(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The earlier Comeback's next look has come and gone: the next one showed it."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    first = turn_of(item)
    assert first is not None
    fake_openai.reply(_check_again(item, 18), when=is_comeback)
    fake_openai.reply(says("The Alfama matched it at €180."), when=is_comeback)

    clock.now = at(15, 5)
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.id != first.id and ended(item))

    assert _replies(rpc, session) == [
        None,
        {"item_id": item, "item": ITEM, "next_check_at": None},
        {"item_id": item, "item": ITEM, "next_check_at": at(18).timestamp()},
    ]


def test_a_silent_comebacks_next_check_shows_on_the_comeback_the_user_saw(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """A silent Comeback shows nothing in the chat, so the later check it set is said under the
    Comeback before it, the newest the user saw."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    first = turn_of(item)
    assert first is not None
    fake_openai.reply(_check_again(item, 18), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(15, 5)
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.id != first.id and ended(item))

    assert item_now(item).check_at == at(18).timestamp()
    assert _replies(rpc, session) == [
        None,
        {"item_id": item, "item": ITEM, "next_check_at": at(18).timestamp()},
    ]


def _page(rpc: Rpc, session: str, before: int | None) -> dict[str, Any]:
    return rpc.call("session.history", {"session_id": session, "turns": 2, "before": before})


def _comebacks_on(page: dict[str, Any]) -> list[dict[str, Any]]:
    return [message["comeback"] for message in page["messages"] if message.get("comeback")]


def _silent_past_a_page(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> tuple[str, str, int]:
    """A chat whose Comeback spoke, then two turns of the user's (a page of `_page`), then a
    silent Comeback that set the item's next check to 18:00: the chat, the item, and the reply
    the Comeback that spoke started."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    first = turn_of(item)
    assert first is not None
    for asked in ("Is breakfast included at the Harbour?", "And at the Alfama?"):
        fake_openai.reply("Yes, both include breakfast.")
        rpc.submit(session, asked)
    fake_openai.reply(_check_again(item, 18), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(15, 5)
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.id != first.id and ended(item))
    return session, item, first.message_id


def test_a_silent_comebacks_next_check_shows_on_the_shown_comeback_an_older_page_holds(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """In a chat long enough to read a page at a time, the later check a silent Comeback set is
    said under the newest Comeback the user saw even when that one is on an older page, and only
    on the page that holds it."""
    session, item, shown = _silent_past_a_page(rpc, fake_openai, clock)

    newest = _page(rpc, session, None)
    older = _page(rpc, session, newest["older"])
    assert shown in [message["id"] for message in older["messages"]]
    assert _comebacks_on(newest) == []
    assert _comebacks_on(older) == [
        {"item_id": item, "item": ITEM, "next_check_at": at(18).timestamp()}
    ]


def test_every_page_says_each_items_next_look_wherever_it_shows(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """A chat window keeps the earlier pages it read and reads only the newest again when a
    Comeback ends: every page says each item's Next look, the reply it shows under and when,
    though another page holds that reply, so the window moves it on the replies it keeps."""
    session, _, shown = _silent_past_a_page(rpc, fake_openai, clock)

    newest = _page(rpc, session, None)
    older = _page(rpc, session, newest["older"])
    said = [{"reply_id": shown, "at": at(18).timestamp()}]
    assert newest["next_looks"] == said
    assert older["next_looks"] == said


def _next_looks_shown(rpc: Rpc, session: str) -> list[tuple[int, float]]:
    """Each reply a window that opens the chat now says Next look under, and when: the run going
    by its snapshot, every other reply by the newest page's `next_looks`, as the app takes them."""
    going = rpc.call("session.resume", {"session_id": session})["inflight"]["comeback"]
    page = rpc.call("session.history", {"session_id": session, "turns": 20})
    said = [
        (look["reply_id"], look["at"])
        for look in page["next_looks"]
        if look["reply_id"] != going["reply_id"]
    ]
    if going["next_check_at"] is not None:
        said.append((going["reply_id"], going["next_check_at"]))
    return said


def test_a_comeback_at_work_says_its_next_look_once_it_shows_something(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """A chat opened, or read again, while a Comeback works says the next check it set once:
    under the Comeback before it while this one has shown the user nothing, under this one once
    it has, as a silent one leaves it on the one before."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    first = turn_of(item)
    assert first is not None
    quiet, spoken = Hold(), Hold()
    fake_openai.reply(_check_again(item, 18), when=is_comeback)
    fake_openai.reply(
        quiet,
        ToolCall("SendToUser", {"content": "The Alfama matched it.", "end_turn": False}),
        when=is_comeback,
    )
    fake_openai.reply(spoken, "", when=is_comeback)

    clock.now = at(15, 5)
    quiet.wait_reached()
    before_it_spoke = _next_looks_shown(rpc, session)
    quiet.release()
    spoken.wait_reached()
    after_it_spoke = _next_looks_shown(rpc, session)
    spoken.release()
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.id != first.id and ended(item))

    second = turn_of(item)
    assert second is not None
    assert before_it_spoke == [(first.message_id, at(18).timestamp())]
    assert after_it_spoke == [(second.message_id, at(18).timestamp())]


def _kept_in_place(_database: sqlite3.Connection, task: tasks.Task) -> tasks.Task:
    return task


def test_a_comebacks_words_after_the_users_turn_leave_its_check_on_the_one_before(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A Comeback whose wake keeps its place before the user's message that went first (one that
    had begun, which the engine never moves; here no wake moves) says its words after the reply
    to the user, and the history shows them in that reply and leaves the Comeback's own reply
    out: the later check it set is said under the Comeback before it, which the chat shows."""
    monkeypatch.setattr(task_openings, "moved_after_overtaking", _kept_in_place)
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    first = turn_of(item)
    assert first is not None
    taken = one_place(rpc, fake_openai, clock, due=15)
    fake_openai.reply(says("Yes, a rooftop one."))
    fake_openai.reply(_check_again(item, 18))
    fake_openai.reply(says("The Alfama matched it at €180."))

    clock.now = at(15)
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.id != first.id)
    rpc.call("prompt.submit", {"session_id": session, "text": ASKED})
    wait_until(lambda: len(turns_in(session)) == 4)
    taken.release()
    wait_until(lambda: all(tasks.terminal(turn) for turn in turns_in(session)))

    shown = rpc.call("session.history", {"session_id": session})["messages"]
    assert [(m["role"], m["text"], m.get("comeback")) for m in shown[2:]] == [
        (
            "atlas",
            "The Harbour dropped to €180.",
            {"item_id": item, "item": ITEM, "next_check_at": at(18).timestamp()},
        ),
        ("rep", ASKED, None),
        ("atlas", "The Alfama matched it at €180.", None),
    ]


def test_each_item_says_its_next_check_under_its_own_comeback(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """Two items followed in one chat: each one's next check is said under its own newest
    Comeback the user saw, and a silent later Comeback of one moves nothing of the other's."""
    config.save_rep_timezone("UTC")
    session, hotel = chat_with_item(fake_openai, rpc, at(9).timestamp())
    added = {
        "action": "add",
        "goal_key": "lisbon-flight",
        "text": FLIGHT,
        "done_when": "A flight is booked, or the user drops it.",
        "next": "Ask which flight to book.",
        "waiting_on": "user",
        "check_at": at(10).timestamp(),
        "check_reason": "the fare was due to change",
        "evidence": "The user asked for a flight to Lisbon and hasn't chosen.",
    }
    flight = str(perform(fake_openai, rpc, session, added)["item"]["id"])
    fake_openai.reply(_check_again(hotel, 15), when=is_comeback)
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(hotel))
    first = turn_of(hotel)
    assert first is not None
    fake_openai.reply(_check_again(flight, 16), when=is_comeback)
    fake_openai.reply(says("The fare to Lisbon held at €90."), when=is_comeback)
    clock.now = at(10, 5)
    wait_until(lambda: ended(flight))
    fake_openai.reply(_check_again(hotel, 18), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(15, 5)
    wait_until(
        lambda: (turn := turn_of(hotel)) is not None and turn.id != first.id and ended(hotel)
    )

    assert _replies(rpc, session) == [
        None,
        None,
        {"item_id": hotel, "item": ITEM, "next_check_at": at(18).timestamp()},
        {"item_id": flight, "item": FLIGHT, "next_check_at": at(16).timestamp()},
    ]


def test_an_item_whose_comebacks_all_stayed_silent_says_its_next_check_nowhere(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(_check_again(item, 15), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert item_now(item).check_at == at(15).timestamp()
    assert _replies(rpc, session) == [None]
    assert rpc.call("session.history", {"session_id": session})["next_looks"] == []
