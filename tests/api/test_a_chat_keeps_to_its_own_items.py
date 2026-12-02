"""A chat reads which open items it opened and which another chat opened, and never turns another
chat's item into its own: a write that changes what that item is about is refused, saying to open
a new item for this chat, while closing it at the user's word still works. The first chat to write
an item is where its check comes back
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md)."""

import json
from typing import Any

import pytest

from tests.api.comeback_chats import at, chat_with_item, item_now
from tests.api.rpc import Rpc
from tests.fakes.clock import MovableClock
from tests.fakes.fake_openai import FakeOpenAI, ToolCall


@pytest.fixture
def clock() -> MovableClock:
    return MovableClock(at(8))


def _outputs(fake: FakeOpenAI) -> list[Any]:
    """Each tool result the last request carried, oldest first."""
    return [
        json.loads(part["output"])
        for part in fake.requests[-1]["input"]
        if part.get("type") == "function_call_output"
    ]


def _turn(fake: FakeOpenAI, rpc: Rpc, session: str, words: str, *calls: ToolCall) -> list[Any]:
    """A turn of the chat `session` making `calls`, one model step each; their results."""
    for call in calls:
        fake.reply(call)
    fake.reply("Done.")
    rpc.submit(session, words)
    return _outputs(fake)[-len(calls) :]


def test_a_chat_cannot_turn_another_chats_item_into_its_own(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    # Live run 2026-11-17-00-03-14-6030: Odense's opening turn read the open items, found the one
    # the Aarhus chat had opened, and rewrote it as "Choose hotel in Odense…". The check still
    # came back to Aarhus, which rewrote it back, and Odense's decision got no item of its own.
    lisbon, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    odense = rpc.call("session.create")["session_id"]
    before = item_now(item)
    repurposed = {
        "action": "write",
        "id": item,
        "version": before.revision,
        "old_string": "the Harbour and the Alfama hotel in Lisbon",
        "new_string": "the Grand and the Lofts in Odense",
        "evidence": "The user is choosing a hotel in Odense.",
    }

    listed, written = _turn(
        fake_openai,
        rpc,
        odense,
        "Grand Hotel Odense or Odense Lofts? I'll decide in 10 minutes.",
        ToolCall("UpdateOpenItems", {"action": "read"}),
        ToolCall("UpdateOpenItems", repurposed),
    )

    assert f"- {item}: The user is choosing between the Harbour" in listed["open_items"]
    assert "opened in another chat" in listed["open_items"]
    assert "error" in written
    assert "Open a new item for this chat" in written["error"]
    after = item_now(item)
    assert (after.text, after.revision) == (before.text, before.revision)

    [own] = _turn(
        fake_openai,
        rpc,
        lisbon,
        "Which of the two again?",
        ToolCall("UpdateOpenItems", {"action": "read"}),
    )
    assert f"- {item}: The user is choosing between the Harbour" in own["open_items"]
    assert "opened in this chat" in own["open_items"]


def test_another_chat_may_still_close_it_at_the_users_word_or_note_on_it(
    rpc: Rpc, fake_openai: FakeOpenAI, clock: MovableClock
) -> None:
    _, item = chat_with_item(fake_openai, rpc, at(9).timestamp())
    other = rpc.call("session.create")["session_id"]
    noted = {
        "action": "write",
        "id": item,
        "version": item_now(item).revision,
        "old_string": "- Whose move: user",
        "new_string": "- Whose move: nobody",
        "evidence": "The user said they'll book it themselves.",
    }

    [note] = _turn(
        fake_openai,
        rpc,
        other,
        "I'll book the Lisbon hotel myself, nothing to chase there.",
        ToolCall("UpdateOpenItems", noted),
    )
    assert "error" not in note
    closed = {"action": "close", "id": item, "why": "dropped", "evidence": "The user said so."}
    [close] = _turn(
        fake_openai,
        rpc,
        other,
        "Close the Lisbon hotel thing.",
        ToolCall("UpdateOpenItems", closed),
    )

    assert "error" not in close
    assert item_now(item).status != "open"
