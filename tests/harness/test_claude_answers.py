"""The words Claude is still writing when a step starts (`claude_answers.AnswerStream`)."""

import asyncio
from collections.abc import AsyncGenerator, AsyncIterator

from claude_agent_sdk import Message
from claude_agent_sdk.types import StreamEvent

from atlas.harness.claude_answers import AnswerStream
from atlas.harness.claude_sends import Words
from atlas.harness.events import MessageDelta, MessageRetract, RunEvent, ToolStart


def test_words_being_written_when_a_step_starts_show_below_it_where_they_are_kept() -> None:
    answer = AnswerStream()
    step = ToolStart("look-1", "SearchRolodex")

    async def steps() -> AsyncGenerator[RunEvent]:
        for event in answer.changes(Words(MessageDelta("And "))):
            yield event
        yield step
        for event in answer.changes(Words(MessageDelta("Sam"))):
            yield event

    async def seen() -> list[RunEvent]:
        return [event async for event in answer.settled(steps())]

    assert asyncio.run(seen()) == [
        MessageDelta("And "),
        MessageRetract("And "),
        step,
        MessageDelta("And "),
        MessageDelta("Sam"),
        MessageRetract("And Sam"),
    ]


def test_thinking_and_a_tools_input_never_show_as_the_answer() -> None:
    deltas = [
        {"type": "thinking_delta", "thinking": "Private."},
        {"type": "signature_delta", "signature": "c2ln"},
        {"type": "input_json_delta", "partial_json": '{"name": "Sam"}'},
        {"type": "text_delta", "text": "Hello."},
    ]

    async def session() -> AsyncIterator[Message]:
        for delta in deltas:
            yield StreamEvent(
                "event-1", "session-1", {"type": "content_block_delta", "delta": delta}
            )

    async def heard() -> list[Message | Words]:
        return [message async for message in AnswerStream().heard(session())]

    assert asyncio.run(heard()) == [Words(MessageDelta("Hello."))]


def test_taking_back_a_post_search_stream_restores_trimmed_trailing_whitespace() -> None:
    from atlas.harness.subscription_turn_common import TurnText

    words = TurnText()
    words.append("Let me look. ")
    words.break_paragraph()
    answer = AnswerStream(words)

    assert answer.changes(Words(MessageDelta("\n"))) == []
    assert answer.changes(Words(MessageDelta("Acme "))) == [
        MessageRetract(" "),
        MessageDelta("\n\nAcme "),
    ]
    assert answer.shown(words.text) == "Let me look.\n\nAcme "
    assert answer.changes(Words(None)) == [
        MessageRetract("\n\nAcme "),
        MessageDelta(" "),
    ]
    assert answer.shown(words.text) == "Let me look. "
