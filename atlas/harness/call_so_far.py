"""What a model call has finished so far, which a stop or a correction that cuts it short keeps,
with checklist credentials redacted from every call before any history, step or event sink."""

import json
from dataclasses import dataclass, field, replace
from typing import cast

from atlas.harness.openai_transport import (
    ModelReply,
    ReasoningDone,
    ReasoningStarted,
    TextDelta,
    ToolCallDone,
)
from atlas.store.sessions import DisplayMetadata, JsonObject, Message, ToolCall
from atlas.text_security import redact
from atlas.tool_names import current_name
from atlas.tools.registry import CALL_DYNAMIC_TOOL, concrete_call, parse_arguments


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


@dataclass
class SoFar:
    """What a model call has finished so far, which a stop or a correction that cuts it short
    keeps; its reply once the whole of it has arrived."""

    # The model making the call, which wrote its reasoning.
    model: str
    text: str = ""
    reasoning: list[JsonObject] = field(default_factory=list[JsonObject])
    calls: list[ToolCall] = field(default_factory=list[ToolCall])
    # A reasoning item has started and not finished.
    reasoning_open: bool = False
    reply: ModelReply | None = None

    def add(self, part: object) -> None:
        match part:
            case TextDelta(text=text):
                self.text += text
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
