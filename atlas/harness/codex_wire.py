"""Pure wire-format helpers for Codex app-server turns."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from atlas.harness.claude_history import PromptPart
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage


def function_tools(tools: object) -> list[JsonObject]:
    return [
        tool
        for tool in cast(list[JsonObject], tools)
        if tool.get("type") == "function" and isinstance(tool.get("name"), str)
    ]


def dynamic_tool(tool: JsonObject) -> JsonObject:
    parameters = tool.get("parameters")
    schema = cast(JsonObject, parameters) if isinstance(parameters, dict) else {}
    return {
        "type": "function",
        "name": str(tool["name"]),
        "description": str(tool.get("description") or ""),
        "inputSchema": {"type": "object", **schema, "properties": schema.get("properties", {})},
    }


def tool_answer(text: str, *, success: bool) -> JsonObject:
    return {"contentItems": [{"type": "inputText", "text": text}], "success": success}


def error_kind(error: JsonObject) -> str | None:
    """Codex's name for what went wrong (`unauthorized`, `usageLimitExceeded`), when it gives
    one."""
    info = error.get("codexErrorInfo")
    if isinstance(info, str):
        return info
    if isinstance(info, dict):
        return next(iter(cast(JsonObject, info)), None)
    return None


def resets_at(limits: JsonObject) -> float | None:
    """When the plan's usage limit resets (Unix seconds), from Codex's rate limits
    (`account/rateLimits/updated`): the latest reset of a window used up; None when none is."""
    windows = [each for each in (limits.get("primary"), limits.get("secondary")) if each]
    resets = [
        float(window["resetsAt"])
        for window in cast(list[JsonObject], windows)
        if isinstance(window.get("usedPercent"), int)
        and cast(int, window["usedPercent"]) >= 100
        and isinstance(window.get("resetsAt"), int)
    ]
    return max(resets) if resets else None


def usage_of(reported: JsonObject) -> Usage:
    """One model call's usage as Codex reports it, at no cost: the user's plan pays for it."""

    def tokens(name: str) -> int:
        value = reported.get(name)
        return value if isinstance(value, int) else 0

    return Usage(
        input_tokens=tokens("inputTokens"),
        cached_tokens=tokens("cachedInputTokens"),
        cache_write_tokens=tokens("cacheWriteInputTokens"),
        output_tokens=tokens("outputTokens"),
    )


def turn_inputs(parts: Sequence[PromptPart]) -> list[JsonObject]:
    """Text and picture parts as Codex `turn/start` `input` items."""
    items: list[JsonObject] = [
        {"type": "text", "text": part, "text_elements": []}
        if isinstance(part, str)
        else {"type": "image", "url": f"data:{part.media_type};base64,{part.data}"}
        for part in parts
    ]
    return items or [{"type": "text", "text": "", "text_elements": []}]
