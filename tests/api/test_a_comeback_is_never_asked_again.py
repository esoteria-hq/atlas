"""Nobody asked for a Comeback's turn, so nothing of it is asked again: a silent one that only
kept its records shows nothing in the chat, a reply it started carries its `comeback`, and the
desktop offers no Ask it again under it; the user's own Ask it again or edit of an earlier message
still runs as it would with no Comeback, dropping the Comeback's turn with what else came after
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from typing import Any

import pytest

from atlas import config
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    ended,
    is_comeback,
    item_now,
    says,
    wait_until,
)
from tests.api.open_item_writes import file_call
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _history(rpc: Rpc, session: str) -> list[dict[str, Any]]:
    return rpc.call("session.history", {"session_id": session})["messages"]


def _ask_again(rpc: Rpc, session: str, shown: list[dict[str, Any]]) -> dict[str, Any]:
    """Ask it again as the desktop sends it: the user's last message in place of itself."""
    [*_, asked] = [message for message in shown if message["role"] == "rep"]
    return rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": asked["text"],
            "truncate_before_message_id": asked["id"],
            "confirm_truncate": True,
        },
    )


def test_a_silent_comeback_that_only_kept_its_records_shows_nothing(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    before = _history(rpc, session)
    later = {
        "action": "edit",
        "id": item,
        "check_at": at(15).timestamp(),
        "check_reason": "the Harbour's rate changes at three",
        "evidence": "Looked again; nothing new.",
    }
    fake_openai.reply(ToolCall("UpdateOpenItems", file_call(later)), when=is_comeback)
    fake_openai.reply("", when=is_comeback)

    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    assert item_now(item).check_at == at(15).timestamp()
    assert _history(rpc, session) == before


def test_a_comebacks_reply_is_marked(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))

    shown = _history(rpc, session)
    assert [m.get("comeback") is not None for m in shown if m["role"] == "atlas"] == [False, True]


def test_after_a_silent_comeback_the_users_last_message_is_asked_again_as_ever(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The user saw nothing new, so Ask it again under Atlas's last typed reply runs as it would
    with no Comeback."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply("", when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    shown = _history(rpc, session)
    fake_openai.reply(says("Still tracking the Lisbon hotel."))

    assert _ask_again(rpc, session, shown)["status"] == "streaming"

    rpc.events_until_complete(session_id=session)
    again = _history(rpc, session)
    assert [(m["role"], m["text"]) for m in again][-1] == (
        "atlas",
        "Still tracking the Lisbon hotel.",
    )
    assert [m["text"] for m in again if m["role"] == "rep"] == [
        m["text"] for m in shown if m["role"] == "rep"
    ]


def test_after_a_spoken_comeback_an_edit_of_the_earlier_message_runs(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    """The edit is the user's own act: it drops what came after, the Comeback's turn included."""
    config.save_rep_timezone("UTC")
    session, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    fake_openai.reply(says("The Harbour dropped to €180."), when=is_comeback)
    clock.now = at(9, 5)
    wait_until(lambda: ended(item))
    [asked] = [m for m in _history(rpc, session) if m["role"] == "rep"]
    fake_openai.reply(says("I'll look at Porto instead."))

    edited = rpc.call(
        "prompt.submit",
        {
            "session_id": session,
            "text": "Find me a hotel in Porto instead.",
            "truncate_before_message_id": asked["id"],
            "confirm_truncate": True,
        },
    )

    assert edited["status"] == "streaming"
    rpc.events_until_complete(session_id=session)
    assert [(m["role"], m["text"]) for m in _history(rpc, session)] == [
        ("rep", "Find me a hotel in Porto instead."),
        ("atlas", "I'll look at Porto instead."),
    ]


def test_a_typed_turns_reply_is_asked_again_as_before(rpc: Rpc, fake_openai: FakeOpenAI) -> None:
    session = rpc.call("session.create")["session_id"]
    fake_openai.reply(says("The Harbour is €210 a night."))
    rpc.submit(session, "How much is the Harbour?")
    shown = _history(rpc, session)
    assert [m.get("comeback") for m in shown if m["role"] == "atlas"] == [None]
    fake_openai.reply(says("The Harbour is €205 a night."))

    assert _ask_again(rpc, session, shown)["status"] == "streaming"

    rpc.events_until_complete(session_id=session)
    again = _history(rpc, session)
    assert [m["text"] for m in again] == [
        "How much is the Harbour?",
        "The Harbour is €205 a night.",
    ]
