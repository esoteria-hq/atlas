"""The answer of a chat that speaks in plain text on the user's Claude plan, shown as Claude writes
it: read from the session's raw stream events, and settled by each block once it comes whole."""

from collections.abc import AsyncGenerator, AsyncIterator

from claude_agent_sdk import AssistantMessage, ClaudeSDKError, Message, TextBlock
from claude_agent_sdk.types import StreamEvent

from atlas.harness.claude_sends import Words
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    MessageRetract,
    RunEvent,
    ToolStart,
)
from atlas.harness.model_errors import PlanLimitFailover


class AnswerStream:
    """The words on screen follow the whole blocks the runner keeps. `ahead` is what shows of a
    block still being written: it goes unless the block comes, or a stop or a correction keeps
    it."""

    def __init__(self) -> None:
        self.ahead = ""

    async def heard(self, messages: AsyncIterator[Message]) -> AsyncIterator[Message | Words]:
        """The session's messages, each raw stream event as what it changes on screen."""
        async for message in messages:
            if not isinstance(message, StreamEvent):
                yield message
                continue
            match message.event:
                case {
                    "type": "content_block_delta",
                    "delta": {"type": "text_delta", "text": str() as text},
                } if text:
                    yield Words(MessageDelta(text))
                case {"type": "message_start"}:
                    # What was being written is begun again.
                    yield Words(None)
                case _:
                    pass

    def changes(self, words: Words) -> list[RunEvent]:
        if not isinstance(words.event, MessageDelta):
            return self.take_back()
        self.ahead += words.event.text
        return [words.event]

    def landed(self, message: AssistantMessage) -> list[RunEvent]:
        """What a whole block changes on screen: nothing when all its words show already."""
        whole = "".join(block.text for block in message.content if isinstance(block, TextBlock))
        if message.error is not None or not whole:
            return []
        if self.ahead.startswith(whole):
            self.ahead = self.ahead.removeprefix(whole)
            return []
        shown = "" if whole.startswith(self.ahead) else self.ahead
        rest = whole if shown else whole.removeprefix(self.ahead)
        self.ahead = ""
        return [*([MessageRetract(shown)] if shown else []), MessageDelta(rest)]

    def take_back(self) -> list[RunEvent]:
        taken, self.ahead = self.ahead, ""
        return [MessageRetract(taken)] if taken else []

    async def settled(self, steps: AsyncGenerator[RunEvent]) -> AsyncGenerator[RunEvent]:
        """`steps`, with the words of a block that never came taken back however they end, unless
        the ending keeps them."""
        try:
            async for event in steps:
                if isinstance(event, ToolStart) and self.ahead:
                    # A step is kept above the block written after it, so it shows above it too.
                    yield MessageRetract(self.ahead)
                    yield event
                    yield MessageDelta(self.ahead)
                    continue
                if isinstance(event, MessageComplete) and not event.text.endswith(self.ahead):
                    for taken in self.take_back():
                        yield taken
                self.ahead = "" if isinstance(event, MessageComplete) else self.ahead
                yield event
        except (TimeoutError, ClaudeSDKError, PlanLimitFailover):
            for taken in self.take_back():
                yield taken
            raise
        for taken in self.take_back():
            yield taken
