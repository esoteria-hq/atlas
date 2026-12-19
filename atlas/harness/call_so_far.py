"""What a model call has finished so far, which a stop or a correction that cuts it short keeps,
with checklist credentials redacted from every call before any history, step or event sink."""

import json
from dataclasses import dataclass, field, replace
from typing import cast

from atlas.harness.openai_transport import (
    CallTraced,
    ModelReply,
    ReasoningDone,
    ReasoningStarted,
    TextDelta,
    ToolCallDone,
    ToolCallStart,
)
from atlas.store.sessions import DisplayMetadata, JsonObject, Message, ToolCall
from atlas.text_security import redact
from atlas.tool_names import current_name
from atlas.tools.registry import CALL_DYNAMIC_TOOL, concrete_call, parse_arguments, thought_line


def safe_call(call: ToolCall) -> ToolCall:
    """Redact checklist credentials before any history, step or event sink, including cuts."""
    name, concrete_arguments = concrete_call(call.name, call.arguments)
    if name != "TodoWrite":
        return call
    arguments = parse_arguments(concrete_arguments)
    if arguments is None:
        return replace(call, arguments='"Invalid checklist arguments."')
    items = arguments.get("todos", arguments.get("items"))
    if isinstance(items, list):
        for item in cast(list[object], items):
            if isinstance(item, dict):
                record = cast(JsonObject, item)
                for name in ("content", "text", "note"):
                    value = record.get(name)
                    if isinstance(value, str):
                        record[name] = redact(value)
    if current_name(call.name) == CALL_DYNAMIC_TOOL:
        wrapper = parse_arguments(call.arguments)
        assert wrapper is not None
        wrapper["arguments"] = arguments
        arguments = wrapper
    return replace(call, arguments=json.dumps(arguments, ensure_ascii=False))


class SoFar:
    """What a model call has finished so far, which a stop or a correction that cuts it short
    keeps; its reply once the whole of it has arrived, and the traced call it is (None: nothing
    traced it)."""

    def __init__(self, model: str, *, text: str = "") -> None:
        self.model = model
        self.call_id: str | None = None
        self._text_parts: list[str] = [text] if text else []
        self.reasoning: list[JsonObject] = []
        self.calls: list[ToolCall] = []
        self.reasoning_open = False
        self.reply: ModelReply | None = None

    @property
    def text(self) -> str:
        if len(self._text_parts) > 1:
            self._text_parts = ["".join(self._text_parts)]
        return self._text_parts[0] if self._text_parts else ""

    @text.setter
    def text(self, value: str) -> None:
        self._text_parts = [value] if value else []

    def add(self, part: object) -> None:
        match part:
            case CallTraced(call_id=call_id):
                self.call_id = call_id
            case TextDelta(text=text):
                self._text_parts.append(text)
            case ReasoningStarted():
                self.reasoning_open = True
            case ReasoningDone(item=item):
                self.reasoning.append(item)
                self.reasoning_open = False
            case ToolCallDone(call=call):
                self.calls.append(safe_call(call))
            case ModelReply():
                self.reply = replace(part, tool_calls=[safe_call(call) for call in part.tool_calls])
            case _:
                pass

    def kept(self) -> Message:
        """The cut call as it is saved, marked interrupted: shaped as a finished reply is (its
        finished reasoning in order, its words, its finished calls). Cut while it was still
        reasoning, with no reasoning item finished, it keeps its words alone (Hermes)."""
        unfinished = self.reasoning_open and not self.reasoning
        calls = [] if unfinished else self.calls
        return Message(
            "assistant",
            self.text,
            reasoning_items=self.reasoning if calls else (),
            tool_calls=calls,
            display_metadata=DisplayMetadata(interrupted=True),
            reasoning_model=self.model,
        )


@dataclass
class ThoughtTracker:
    """Accumulates user-visible reasoning summary lines and elapsed seconds during one call."""

    thoughts: list[str] = field(default_factory=list[str])
    started_at: float | None = None
    ended_at: float | None = None

    def note(self, part: object, now: float) -> None:
        match part:
            case ReasoningStarted():
                if self.started_at is None:
                    self.started_at = now
            case ReasoningDone():
                if self.started_at is not None:
                    self.ended_at = now
            case TextDelta() | ToolCallStart():
                if self.started_at is not None and self.ended_at is None:
                    self.ended_at = now
            case _:
                pass

    def record(self, text: str, now: float) -> None:
        if self.started_at is None:
            self.started_at = now
        self.ended_at = now
        if line := thought_line(text):
            self.thoughts.append(line)

    def attach(self, reply: ModelReply, *, speaks: bool, now: float) -> ModelReply:
        if speaks or not self.thoughts:
            return reply
        end = self.ended_at if self.ended_at is not None else now
        seconds = round(max(0.0, end - self.started_at), 2) if self.started_at is not None else None
        return replace(reply, thoughts=tuple(self.thoughts), thought_seconds=seconds)
