"""A Comeback is news, not a click
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from typing import Any

import pytest

from atlas import config
from atlas.harness.undelivered_reply import (
    UNDELIVERED_REPLY,
    UNSENT_COMEBACK,
    UNSENT_WAKE_REPLY,
)
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    ended,
    is_comeback,
    item_now,
    turn_of,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall, task_note

WOKEN = (
    "[Atlas note, not from the user] This turn owes no reply. Before you decide, re-read each "
    "source the item and this note name (reads only, nothing sent); then send one only when "
    'the "When you come back to a quiet chat" rules in the wake note call for it.'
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
