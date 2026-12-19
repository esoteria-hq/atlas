"""Responses API stream parts and per-event accumulation."""

from dataclasses import dataclass, field, replace

from openai.types.responses import (
    ResponseFunctionCallArgumentsDeltaEvent,
    ResponseFunctionToolCall,
    ResponseIncompleteEvent,
    ResponseOutputItemAddedEvent,
    ResponseOutputItemDoneEvent,
    ResponseOutputMessage,
    ResponseReasoningItem,
    ResponseReasoningSummaryPartDoneEvent,
    ResponseReasoningTextDoneEvent,
    ResponseTextDeltaEvent,
)

from atlas.harness.model_markup import json_cleaned, text_without_dsml
from atlas.store.sessions import DisplayMetadata, JsonObject, Message, ToolCall
from atlas.store.usage import Usage


@dataclass(frozen=True)
class TextDelta:
    text: str


@dataclass(frozen=True)
class ToolCallStart:
    """A function call the model has begun writing."""

    call_id: str
    name: str


@dataclass(frozen=True)
class ToolCallArgsDelta:
    """The next piece of raw JSON arguments for an open function call."""

    call_id: str
    delta: str


@dataclass(frozen=True)
class ToolCallDone:
    """A function call the model has finished writing; the reply may still go on after it."""

    call: ToolCall


@dataclass(frozen=True)
class ReasoningStarted:
    """The model began a reasoning item; it is complete only once its ReasoningDone arrives."""


@dataclass(frozen=True)
class ReasoningDone:
    """A reasoning item the model has finished, as it is stored and resent."""

    item: JsonObject


@dataclass(frozen=True)
class ReasoningThought:
    """One finished part of a reasoning summary, as OpenAI words it: "**Heading**\n\nDetail", or
    of reasoning an API returns as plain text."""

    text: str


@dataclass(frozen=True)
class CallTraced:
    """The call is traced as `call_id` (`store.traces`), which a correction that cuts it short
    names."""

    call_id: str


@dataclass(frozen=True)
class ModelReply:
    """The finished reply of `model`: its text, the encrypted reasoning items to store with it,
    the function calls it made, in order, its usage, and the traced call that made it (`call_id`,
    which recording its usage names; None when nothing traced it)."""

    model: str
    text: str
    reasoning_items: list[JsonObject] = field(default_factory=list[JsonObject])
    tool_calls: list[ToolCall] = field(default_factory=list[ToolCall])
    usage: Usage = Usage()
    call_id: str | None = None
    thoughts: tuple[str, ...] = ()
    thought_seconds: float | None = None
    truncated: bool = False

    def message(self) -> Message:
        """The reply as the assistant message stored and sent back with the history."""
        display = (
            DisplayMetadata(thoughts=self.thoughts, thought_seconds=self.thought_seconds)
            if self.thoughts or self.thought_seconds is not None
            else DisplayMetadata()
        )
        return Message(
            "assistant",
            self.text,
            reasoning_items=self.reasoning_items,
            tool_calls=self.tool_calls,
            display_metadata=display,
            reasoning_model=self.model,
        )


type StreamPart = (
    CallTraced
    | TextDelta
    | ReasoningStarted
    | ReasoningThought
    | ReasoningDone
    | ToolCallStart
    | ToolCallArgsDelta
    | ToolCallDone
    | ModelReply
)


class StreamAccumulator:
    """Accumulates one Responses API stream into a `ModelReply` and emitted `StreamPart`s."""

    def __init__(self, reply: ModelReply, api_name: str) -> None:
        self.reply = reply
        self.api_name = api_name
        self._streamed_parts: list[str] = []
        self.thoughts: list[str] = []
        self.open_calls: dict[str, str] = {}
        self.failure: tuple[int | None, str | None, str] | None = None

    @property
    def streamed(self) -> str:
        if len(self._streamed_parts) > 1:
            self._streamed_parts = ["".join(self._streamed_parts)]
        return self._streamed_parts[0] if self._streamed_parts else ""

    @streamed.setter
    def streamed(self, value: str) -> None:
        self._streamed_parts = [value] if value else []

    def step(self, event: object) -> StreamPart | None:
        match event:
            case ResponseTextDeltaEvent(delta=delta):
                self._streamed_parts.append(delta)
                return TextDelta(delta)
            case ResponseOutputItemAddedEvent(item=ResponseReasoningItem()):
                return ReasoningStarted()
            case ResponseOutputItemAddedEvent(item=ResponseFunctionToolCall() as item):
                if item.id:
                    self.open_calls[item.id] = item.call_id
                return ToolCallStart(item.call_id, item.name)
            case ResponseFunctionCallArgumentsDeltaEvent(item_id=item_id, delta=delta):
                if (call_id := self.open_calls.get(item_id)) is not None and delta:
                    return ToolCallArgsDelta(call_id, delta)
            case ResponseReasoningSummaryPartDoneEvent(part=part):
                self.thoughts.append(part.text)
                return ReasoningThought(part.text)
            case ResponseReasoningTextDoneEvent(text=text):
                self.thoughts.append(text)
                return ReasoningThought(text)
            case ResponseOutputItemDoneEvent(item=ResponseReasoningItem() as item):
                # Stored from the done item: only it carries the encrypted content.
                stored: JsonObject = item.model_dump(mode="json", exclude_none=True)
                if item.encrypted_content:
                    stored["summary"] = []
                reasoning = [*self.reply.reasoning_items, stored]
                self.reply = replace(self.reply, reasoning_items=reasoning)
                return ReasoningDone(stored)
            case ResponseOutputItemDoneEvent(item=ResponseFunctionToolCall() as item):
                call = ToolCall(item.call_id, item.name, json_cleaned(item.arguments))
                self.reply = replace(self.reply, tool_calls=[*self.reply.tool_calls, call])
                return ToolCallDone(call)
            case ResponseOutputItemDoneEvent(item=item):
                self.reply = _with_item(self.reply, item)
            case ResponseIncompleteEvent(response=response):
                details = response.incomplete_details
                why = details.reason if details and details.reason else "unknown"
                stopped = f"{self.api_name} stopped it: {why}"
                self.failure = (None, f"incomplete:{why}", stopped)
            case _:
                pass
        return None


def _with_item(reply: ModelReply, item: object) -> ModelReply:
    match item:
        case ResponseOutputMessage(content=parts):
            text = "".join(part.text for part in parts if part.type == "output_text")
            return replace(reply, text=reply.text + text_without_dsml(text))
        case _:
            return reply
