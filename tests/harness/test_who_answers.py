"""Where a chat says another AI took over (`who_answers`, `store.ai_changes`): only for turns of the
user's own, and at a message the chat still shows."""

import sqlite3
from collections.abc import AsyncGenerator, Iterator
from contextlib import closing

import pytest

from atlas.api.inflight_reply import InflightReply
from atlas.harness.events import AiChanged, MessageDelta, MessageSentDelta, RunEvent
from atlas.harness.who_answers import Answering, noted
from atlas.store import ai_changes, tasks
from atlas.store.ai_changes import AiChange
from atlas.store.db import connect
from atlas.store.display_metadata import DisplayMetadata
from atlas.store.sessions import Message, add_message, create_session

pytestmark = pytest.mark.anyio

NOW = 1_800_000_000.0
WORDS = MessageDelta("A")


@pytest.fixture
def database() -> Iterator[sqlite3.Connection]:
    with closing(connect()) as database:
        create_session(database, "c", source="chat", model="m", now=NOW)
        yield database


async def _turn(
    database: sqlite3.Connection,
    ai: str,
    *,
    from_atlas: bool = False,
    says: RunEvent = WORDS,
) -> list[AiChange]:
    """A turn `ai` answers, the user's or one Atlas woke for itself: the changes it noted."""
    shown = DisplayMetadata(from_atlas=from_atlas, hidden=from_atlas)
    asked = add_message(database, "c", Message("user", "Q", display_metadata=shown), now=NOW)
    task = tasks.begin(
        database,
        session_id="c",
        message_id=asked,
        instruction="Q",
        trigger="chat",
        toolset="chat",
        owner="runner",
        now=NOW,
    )

    async def answers() -> AsyncGenerator[RunEvent]:
        yield says

    events = [event async for event in noted(answers(), database, task, Answering(ai, NOW))]
    assert events[-1] == says, "a change shows above what the new AI says"
    add_message(database, "c", Message("assistant", "A"), now=NOW)
    return [event.change for event in events if isinstance(event, AiChanged)]


async def test_a_wake_of_atlass_own_does_not_hide_the_change_the_user_sees(
    database: sqlite3.Connection,
) -> None:
    assert await _turn(database, "Claude") == []
    assert await _turn(database, "ChatGPT", from_atlas=True) == []
    assert await _turn(database, "ChatGPT") == [AiChange("ChatGPT", "Claude")]


async def test_a_change_shows_as_soon_as_the_new_ais_message_does(
    database: sqlite3.Connection,
) -> None:
    await _turn(database, "ChatGPT")
    changes = await _turn(database, "Claude", says=MessageSentDelta("send-1", "A"))
    assert changes == [AiChange("Claude", "ChatGPT")]


async def test_a_change_right_after_a_summary_is_kept_where_the_chat_shows_it(
    database: sqlite3.Connection,
) -> None:
    await _turn(database, "Claude")
    asked = add_message(database, "c", Message("user", "Q"), now=NOW)
    add_message(database, "c", Message("user", "Earlier.", summary=True), now=NOW)

    assert ai_changes.newest_message(database, "c") == asked


def test_a_reply_read_while_it_goes_keeps_the_words_on_each_side_of_the_change_apart() -> None:
    reply = InflightReply(prompt="Q")
    for event in (
        MessageDelta("Half of it."),
        AiChanged(AiChange("ChatGPT", "Claude")),
        MessageDelta("The "),
        MessageDelta("rest."),
    ):
        reply.add(event)

    assert [part.model_dump()["text"] for part in reply.parts] == ["Half of it.", "The rest."]
    assert [change.at for change in reply.ai_changes] == [1]
