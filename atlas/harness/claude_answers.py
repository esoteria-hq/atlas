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
from atlas.harness.subscription_turn_common import TurnText, join_turn_text


def _common_prefix_len(left: str, right: str) -> int:
    limit = min(len(left), len(right))
    index = 0
    while index < limit and left[index] == right[index]:
        index += 1
    return index


class AnswerStream:
    """The words on screen follow the whole blocks the runner keeps. `ahead` is what shows of a
    block still being written: it goes unless the block comes, or a stop or a correction keeps
    it."""

    def __init__(self, words: TurnText | None = None) -> None:
        self._words = words
        self.ahead = ""
        self._trimmed = ""

    def shown(self, committed: str) -> str:
        return committed.removesuffix(self._trimmed) + self.ahead

    def reset(self) -> None:
        self.ahead = ""
        self._trimmed = ""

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
        text = words.event.text
        if not self.ahead and self._words is not None and self._words.needs_break:
            if not text.strip():
                return []
            base = self._words.text
            kept = base.rstrip(" \t\r\n")
            self._trimmed = base[len(kept) :]
            added = join_turn_text(base, text)[len(kept) :]
            self.ahead = added
            return [
                *([MessageRetract(self._trimmed)] if self._trimmed else []),
                MessageDelta(added),
            ]
        self.ahead += text
        return [words.event]

    def landed(self, message: AssistantMessage, before: str = "") -> list[RunEvent]:
        """What a whole block changes on screen: nothing when all its words show already."""
        if message.error is not None:
            return []
        if self._words is None:
            whole = "".join(block.text for block in message.content if isinstance(block, TextBlock))
            return self._reconcile(self.ahead, whole) if whole else []
        after = self._words.text
        return [] if after == before else self._reconcile(self.shown(before), after)

    def _reconcile(self, shown: str, target: str) -> list[RunEvent]:
        if shown.startswith(target):
            self.ahead = shown.removeprefix(target)
            self._trimmed = ""
            return []
        prefix = _common_prefix_len(shown, target)
        retract, add = shown[prefix:], target[prefix:]
        self.reset()
        return [
            *([MessageRetract(retract)] if retract else []),
            *([MessageDelta(add)] if add else []),
        ]

    def take_back(self) -> list[RunEvent]:
        taken, trimmed = self.ahead, self._trimmed
        self.reset()
        return [
            *([MessageRetract(taken)] if taken else []),
            *([MessageDelta(trimmed)] if trimmed else []),
        ]

    def _reposition_for_step(self, step: ToolStart) -> list[RunEvent]:
        # A step is kept above the block written after it, so it shows above it too.
        ahead = self.ahead
        events: list[RunEvent] = [*self.take_back(), step]
        self.ahead = (
            ahead.lstrip("\r\n") if self._words is not None and not self._words.text else ahead
        )
        if self.ahead:
            events.append(MessageDelta(self.ahead))
        return events

    async def settled(self, steps: AsyncGenerator[RunEvent]) -> AsyncGenerator[RunEvent]:
        """`steps`, with the words of a block that never came taken back however they end, unless
        the ending keeps them."""
        try:
            async for event in steps:
                if isinstance(event, ToolStart) and (self.ahead or self._trimmed):
                    for moved in self._reposition_for_step(event):
                        yield moved
                    continue
                if isinstance(event, MessageComplete):
                    if not event.text.endswith(self.ahead):
                        for taken in self.take_back():
                            yield taken
                    self.reset()
                yield event
        except (TimeoutError, ClaudeSDKError, PlanLimitFailover):
            for taken in self.take_back():
                yield taken
            raise
        for taken in self.take_back():
            yield taken
