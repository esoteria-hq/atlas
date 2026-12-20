"""What a run's turn on the user's Claude subscription tells Claude first
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import json
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from typing import Any, cast

from atlas.config import Effort, token_trials
from atlas.pictures import Picture
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage

# Atlas's tools as Claude is offered them: `SendToUser` is `mcp__atlas__SendToUser`.
ATLAS_TOOLS = "mcp__atlas__"

type PromptPart = str | Picture

_OPENING = (
    "The chat so far, from Atlas's record. The instructions above call your tools by their"
    f" names; you have them as {ATLAS_TOOLS}<name> (SendToUser is {ATLAS_TOOLS}SendToUser)."
    " Call one tool at a time."
)
_OPENING_PARALLEL = (
    "The chat so far, from Atlas's record. The instructions above call your tools by their"
    f" names; you have them as {ATLAS_TOOLS}<name> (SendToUser is {ATLAS_TOOLS}SendToUser)."
    " Batch independent read tool calls in parallel when useful."
)
_CLOSING = "Carry on from the last message above."
_PICTURE = "(a picture)"


def first_message(
    items: Sequence[JsonObject], opening: str | None = None
) -> tuple[PromptPart, ...]:
    """The chat so far after `opening`, each of the Responses API input `items` one tagged block in
    order: the user's words and any attached pictures, Atlas's notes (the session context and Task
    notes), the words and calls of Atlas's earlier steps and each call's result; reasoning is left
    out, as it went only to the model that wrote it."""
    if opening is None:
        opening = _OPENING_PARALLEL if "parallel_subscription_tools" in token_trials() else _OPENING
    return _join_blocks([[opening], *_blocks(items), [_CLOSING]])


def follow_up(items: Sequence[JsonObject]) -> tuple[PromptPart, ...]:
    """What a warm Claude or Codex session hears next after a mid-run user message: only the new
    tagged blocks (and any attached pictures) since the last step, then the closing prompt."""
    return _join_blocks([*_blocks(items), [_CLOSING]])


def one_shot(items: Sequence[JsonObject]) -> tuple[PromptPart, ...]:
    """A call beside a run as Claude or Codex is asked it: one user message's words and pictures
    as they are, else each of the input `items` one tagged block, as a run's first message has
    them."""
    match items:
        case [{"type": "message", "role": "user", "content": content}]:
            return tuple(_content_parts(content))
        case _:
            return _join_blocks(_blocks(items))


def claude_prompt(parts: Sequence[PromptPart]) -> str | AsyncIterable[dict[str, Any]]:
    """Text-only parts as a plain string, or mixed text and picture parts as one Claude SDK
    multimodal user message stream."""
    if not any(isinstance(part, Picture) for part in parts):
        return "\n".join(cast(Sequence[str], parts))
    content: list[dict[str, Any]] = [
        {"type": "text", "text": part}
        if isinstance(part, str)
        else {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": part.media_type,
                "data": part.data,
            },
        }
        for part in parts
    ]

    async def stream() -> AsyncIterator[dict[str, Any]]:
        yield {
            "type": "user",
            "message": {"role": "user", "content": content},
            "parent_tool_use_id": None,
        }

    return stream()


def _blocks(items: Sequence[JsonObject]) -> list[list[PromptPart]]:
    named: dict[str, str] = {}
    blocks: list[list[PromptPart]] = []
    for item in items:
        match item:
            case {"type": "message", "role": str() as role, "content": content}:
                parts = _content_parts(content)
                if parts:
                    blocks.append(_block(_ROLES.get(role, "user"), parts))
            case {"type": "function_call", "call_id": str() as call_id, "name": str() as name}:
                named[call_id] = name
                arguments = str(item.get("arguments") or "{}")
                blocks.append(_block("atlas_called", [arguments], tool=name))
            case {"type": "function_call_output", "call_id": str() as call_id}:
                output = _content_parts(item.get("output"))
                blocks.append(_block("result", output or [""], tool=named.get(call_id, "")))
            case _:
                pass
    return blocks


_ROLES = {"user": "user", "developer": "atlas_note", "assistant": "atlas"}


def _content_parts(content: object) -> list[PromptPart]:
    if isinstance(content, str):
        return [content] if content else []
    if not isinstance(content, list):
        return []
    parts: list[PromptPart] = []
    for part in cast(list[object], content):
        match part:
            case {"type": "input_text" | "output_text", "text": str() as text}:
                parts.append(text)
            case {"type": "input_image", "image_url": str() as url}:
                picture = _data_url_picture(url)
                parts.append(picture if picture is not None else _PICTURE)
            case {"type": "input_image"}:
                parts.append(_PICTURE)
            case _:
                pass
    return _merge_strings(parts, "\n")


def _data_url_picture(url: object) -> Picture | None:
    if not isinstance(url, str) or not url.startswith("data:"):
        return None
    media_type, marker, data = url.removeprefix("data:").partition(";base64,")
    if not marker or not media_type or not data:
        return None
    return Picture(media_type, data)


def _block(tag: str, content: Sequence[PromptPart], *, tool: str | None = None) -> list[PromptPart]:
    named = f" tool={json.dumps(tool)}" if tool is not None else ""
    return _merge_strings([f"<{tag}{named}>", *content, f"</{tag}>"], "\n")


def _join_blocks(sections: Sequence[Sequence[PromptPart]]) -> tuple[PromptPart, ...]:
    merged: list[PromptPart] = []
    for section in sections:
        for index, part in enumerate(section):
            if index == 0 and merged and isinstance(merged[-1], str) and isinstance(part, str):
                merged[-1] = f"{merged[-1]}\n\n{part}"
            else:
                merged.append(part)
    return tuple(merged)


def _merge_strings(parts: Sequence[PromptPart], separator: str) -> list[PromptPart]:
    merged: list[PromptPart] = []
    for part in parts:
        if merged and isinstance(merged[-1], str) and isinstance(part, str):
            merged[-1] = f"{merged[-1]}{separator}{part}"
        else:
            merged.append(part)
    return merged


def function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def tool_schema(parameters: object) -> dict[str, Any]:
    schema = cast(dict[str, Any], parameters) if isinstance(parameters, dict) else {}
    return {"type": "object", **schema, "properties": schema.get("properties", {})}


def argument_key(arguments: object) -> str:
    return json.dumps(arguments, sort_keys=True, ensure_ascii=False)


def claude_effort(effort: Effort) -> Any:
    if effort in ("none", "minimal", "low"):
        return "low"
    if effort == "medium":
        return "medium"
    if effort == "xhigh":
        return "xhigh"
    if effort in ("max", "ultra"):
        return "max"
    return "high"


def usage_of(reported: dict[str, Any]) -> Usage:
    """Claude's usage report as Atlas counts it, at no cost: the user's plan pays for it."""

    def tokens(name: str) -> int:
        value = reported.get(name)
        return value if isinstance(value, int) else 0

    return Usage(
        input_tokens=tokens("input_tokens"),
        cached_tokens=tokens("cache_read_input_tokens"),
        cache_write_tokens=tokens("cache_creation_input_tokens"),
        output_tokens=tokens("output_tokens"),
    )
