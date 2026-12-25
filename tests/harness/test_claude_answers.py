"""The words Claude is still writing when a step starts (`claude_answers.AnswerStream`)."""

import asyncio
from collections.abc import AsyncGenerator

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
