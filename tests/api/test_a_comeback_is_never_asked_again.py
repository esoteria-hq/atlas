"""Nobody asked for a Comeback's turn, so nothing of it is asked again
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

from typing import Any

import pytest

from atlas import config
from tests.api.comeback_chats import (
    at,
    chat_with_item,
    ended,
    is_comeback,
    says,
    wait_until,
)
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _history(rpc: Rpc, session: str) -> list[dict[str, Any]]:
    return rpc.call("session.history", {"session_id": session})["messages"]


def _ask_again(rpc: Rpc, session: str, shown: list[dict[str, Any]]) -> dict[str, Any]:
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


def test_after_a_silent_comeback_the_users_last_message_is_asked_again_as_ever(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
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
