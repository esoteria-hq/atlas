"""A Comeback is news, not a click: it owes no reply, so it may end without a message, its words
alone stay private and nothing reminds it to reply, and the chat shows nothing new; its note says
which Open item came due, how long ago the user last wrote, how often Atlas wrote there on its
own since, what it last said and when it last came back, and the chat's other open items
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from contextlib import closing
from typing import Any

import pytest

from atlas import config
from atlas.harness import task_authority
from atlas.harness.undelivered_reply import (
    UNDELIVERED_REPLY,
    UNSENT_COMEBACK,
    UNSENT_WAKE_REPLY,
)
from atlas.store import open_items, tasks
from atlas.store.db import connect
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
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

WOKEN = (
    "[Atlas note, not from the user] This turn owes no reply. Before you decide, re-read each "
    "source the item and this note name (reads only, nothing sent); then send one only when "
    'Proactivity\'s "When you come back to a quiet chat" calls for it.'
)


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _comebacks(fake: FakeOpenAI, since: int = 0) -> list[dict[str, Any]]:
    return [body for body in fake.requests[since:] if is_comeback(body)]


def _reminded(body: dict[str, Any]) -> bool:
    return is_comeback(body) and UNSENT_COMEBACK in str(body)


@pytest.mark.parametrize("words", ["", "Nothing changed on either hotel; staying quiet."])
def test_a_comeback_that_sends_nothing_shows_nothing_and_is_never_told_to_reply(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock, words: str
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = rpc.call("session.history", {"session_id": session})["messages"]
    # Words alone are told once they reached nobody (`UNSENT_COMEBACK`), and it ends quietly.
    fake_openai.reply("", when=_reminded)
    fake_openai.reply(words, when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    turn = turn_of(item)
    assert turn is not None and turn.status == "completed"
    request = _comebacks(fake_openai)[0]
    assert UNSENT_WAKE_REPLY not in str(_comebacks(fake_openai))
    assert "This turn owes no reply" in task_note(request)
    assert rpc.call("session.history", {"session_id": session})["messages"] == before
    assert item_now(item).check_at is None


NUDGE = "The Harbour hold lapses at 19:30. Say the word and I'll book it, or tell me to drop it."
FLIPS = "One thing changed since my take, and it flips it: the Harbour dropped to €175."


def test_a_comebacks_news_written_as_words_is_sent_once_it_is_told_nobody_saw_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # Live re-drive 2026-11-16 (P2 GHEN-cb1-forced): the news was its final words, no SendToUser,
    # and its row ended "done, nothing".
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(ToolCall("SendToUser", {"content": FLIPS, "end_turn": True}), when=_reminded)
    fake_openai.reply(FLIPS, when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert [_reminded(each) for each in _comebacks(fake_openai)] == [False, True]
    reply = rpc.call("session.history", {"session_id": session})["messages"][-1]
    assert [part["content"] for part in reply["parts"] if part["kind"] == "message"] == [FLIPS]
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert notice["heading"] == FLIPS


def test_a_comebacks_closing_words_after_its_message_never_show(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # Live runs 2026-11-16 (D-r2-cb1, D-r2-cb2, D-r3-cb1): the nudge went without end_turn, the
    # item was written, the run ended on bare words, was told nobody saw them, ended on bare words
    # again, and those showed in the chat and headed the notification.
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(ToolCall("SendToUser", {"content": NUDGE}), when=is_comeback)
    fake_openai.reply(ToolCall("SearchPastChats", {"query": "Harbour hold"}), when=is_comeback)
    fake_openai.reply("I've sent the nudge and set a check for 18:30.", when=is_comeback)
    fake_openai.reply("The nudge went out; I'll leave it there.", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    told = str(_comebacks(fake_openai))
    assert UNDELIVERED_REPLY not in told and UNSENT_COMEBACK not in told
    reply = rpc.call("session.history", {"session_id": session})["messages"][-1]
    assert [part["content"] for part in reply["parts"] if part["kind"] == "message"] == [NUDGE]
    [notice] = rpc.call("notification.claim", {"device_id": "mac"})["notifications"]
    assert notice["heading"] == NUDGE


def test_the_comebacks_note_says_what_came_due_since_when_the_user_is_quiet_and_what_else_is_open(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    dinner = {
        "action": "add",
        "goal_key": "lisbon-dinner",
        "text": "The user wants a table for four in Alfama on Saturday.",
        "done_when": "A table is booked.",
        "next": "Ask which night.",
        "waiting_on": "user",
        "check_at": at(15).timestamp(),
        "check_reason": "the restaurant opens bookings at three",
        "evidence": "The user asked for a dinner table.",
    }
    other = str(perform(fake_openai, rpc, session, dinner)["item"]["id"])
    fake_openai.reply(says("The Harbour dropped to €180 a night."), when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    [first] = _comebacks(fake_openai)
    said = task_note(first)
    assert f"This run follows up Open item {item}." in said
    assert "It runs because: the Harbour's rate was due to change. Its sources: " in said
    assert (
        "The item: “The user is choosing between the Harbour and the Alfama hotel in Lisbon.”. "
        "Waiting on: user. Done when: A hotel is booked, or the user drops it.\n" in said
    )
    assert WOKEN in said
    assert (
        "The user last wrote here 1 hour ago (Friday, October 09, 2026, 08:00 (UTC, UTC+00:00))."
        in said
    )
    assert "You have written here on your own 0 times since then." in said
    assert f"Other open items this chat opened: {other} (“The user wants a table" in said
    assert "Next check Friday, October 09, 2026, 15:00 (UTC, UTC+00:00))." in said
    assert "SendToUser" in [tool.get("name") for tool in first["tools"]]

    with closing(connect()) as database:
        found = open_items.get(database, item)
        assert found is not None
        open_items.change(
            database,
            item,
            found.revision,
            {"check_at": at(13).timestamp(), "check_reason": "the Harbour's offer ends at two"},
            evidence="Looked again.",
            task_id="",
            now=at(9, 10).timestamp(),
        )
    asked = len(fake_openai.requests)
    fake_openai.reply("", when=is_comeback)
    clock.now = at(13, 5)
    wait_until(lambda: (turn := turn_of(item)) is not None and turn.created_at > at(13).timestamp())
    wait_until(lambda: ended(item))

    [second] = _comebacks(fake_openai, asked)
    again = task_note(second)
    assert (
        "The user last wrote here 5 hours ago (Friday, October 09, 2026, 08:00 (UTC, UTC+00:00))."
        in again
    )
    assert (
        "You have written here on your own 1 time since then; the last time you said: "
        '"The Harbour dropped to €180 a night.". You last came back here 4 hours ago.' in again
    )
    turn = turn_of(item)
    assert turn is not None
    with closing(connect()) as database:
        directions = task_authority.of(database, tasks.find(database, turn.id) or turn)
    assert not any("Nobody wrote" in each.text for each in directions.user_directions)
