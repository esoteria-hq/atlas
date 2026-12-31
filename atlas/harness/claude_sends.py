"""A reply on the user's Claude plan as Claude writes it: SendToUser's words read from the session's
raw stream events, and taken back when their call never comes."""

from collections.abc import AsyncGenerator, AsyncIterator
from dataclasses import dataclass
from typing import Any

from claude_agent_sdk import AssistantMessage, ClaudeSDKError, Message
from claude_agent_sdk.types import StreamEvent

from atlas.harness.claude_history import ATLAS_TOOLS
from atlas.harness.events import (
    MessageComplete,
    MessageDelta,
    MessageSentDelta,
    MessageSentRetract,
    RunEvent,
    ToolStart,
)
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.send_stream import SendStreamParser
from atlas.tools.registry import SEND_TO_USER

# SendToUser, as a Claude session names it.
SEND = ATLAS_TOOLS + SEND_TO_USER

type _Change = MessageSentDelta | MessageSentRetract


@dataclass(frozen=True)
class Words:
    """What a raw stream event changes on screen; None: a message began, so what no whole block
    settled goes."""

    event: MessageDelta | _Change | None


class SendStreams:
    """The words of each SendToUser (`tool`, as the session names it) that a Claude session
    writes, from the session's raw stream events. A message cut off, or begun again by Claude Code
    itself, retracts each call it wrote words of; `changes` drops that for a call that came."""

    ahead = ""

    def __init__(self, tool: str) -> None:
        self._tool = tool
        self._writing: tuple[str, SendStreamParser] | None = None
        self._wrote: list[str] = []
        # The sends on screen whose calls haven't come.
        self._on_screen: set[str] = set()

    async def heard(self, messages: AsyncIterator[Message]) -> AsyncIterator[Message | Words]:
        """The session's messages, each raw stream event as what it changes on screen."""
        async for message in messages:
            if isinstance(message, StreamEvent):
                for words in self.read(message.event):
                    yield Words(words)
            else:
                yield message

    def changes(self, words: Words) -> list[RunEvent]:
        match words.event:
            case MessageSentRetract(call_id=call_id) if call_id not in self._on_screen:
                return []
            case None:
                return []
            case event:
                return [event]

    def landed(self, message: AssistantMessage, before: str = "") -> list[RunEvent]:
        """Nothing: plain text is private in a chat that talks through SendToUser."""
        del message, before
        return []

    def shown(self, committed: str) -> str:
        return committed

    def reset(self) -> None:
        return None

    def take_back(self) -> list[RunEvent]:
        taken: list[RunEvent] = [MessageSentRetract(call_id) for call_id in self._on_screen]
        self._on_screen.clear()
        return taken

    async def settled(self, steps: AsyncGenerator[RunEvent]) -> AsyncGenerator[RunEvent]:
        """`steps`, with the words whose call never came taken back however they end."""
        try:
            async for event in steps:
                match event:
                    case MessageSentDelta(call_id=call_id):
                        self._on_screen.add(call_id)
                    case MessageSentRetract(call_id=call_id) | ToolStart(call_id=call_id):
                        self._on_screen.discard(call_id)
                    case MessageComplete():
                        for taken in self.take_back():
                            yield taken
                    case _:
                        pass
                yield event
        except (TimeoutError, ClaudeSDKError, PlanLimitFailover):
            for taken in self.take_back():
                yield taken
            raise
        for taken in self.take_back():
            yield taken

    def read(self, event: dict[str, Any]) -> list[_Change]:
        """What one stream event changes on screen; nothing for one that isn't a send's."""
        match event:
            case {"type": "content_block_delta", "delta": {"partial_json": str() as chunk}}:
                return self._write(chunk)
            case {
                "type": "content_block_start",
                "content_block": {"type": "tool_use", "id": str() as call_id, "name": self._tool},
            }:
                self._writing = (call_id, SendStreamParser())
                self._wrote.append(call_id)
            case {"type": "content_block_start" | "content_block_stop"}:
                self._writing = None
            case {"type": "message_stop"} if self._writing is not None:
                call_id, self._writing = self._writing[0], None
                return [MessageSentRetract(call_id)]
            case {"type": "message_start"}:
                wrote, self._wrote, self._writing = self._wrote, [], None
                return [MessageSentRetract(call_id) for call_id in wrote]
            case _:
                pass
        return []

    def _write(self, chunk: str) -> list[_Change]:
        if self._writing is None:
            return []
        call_id, parser = self._writing
        update = parser.feed(chunk)
        said: list[_Change] = []
        if update.delta:
            said.append(MessageSentDelta(call_id, update.delta))
        return [*said, MessageSentRetract(call_id)] if update.retract else said
