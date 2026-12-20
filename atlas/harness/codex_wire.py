"""Pure wire-format helpers for Codex app-server turns."""

from __future__ import annotations

from collections.abc import Sequence
from typing import cast

from atlas.config import token_trials
from atlas.harness import codex_program, codex_subscription, subscription_choice
from atlas.harness.claude_history import PromptPart
from atlas.harness.events import RunFailure
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage

NOT_SIGNED_IN = (
    "Atlas can't use your ChatGPT subscription: Codex isn't signed in. Run `codex login` once and"
    " sign in with ChatGPT, or choose another in Settings › Language."
)
ON_AN_API_KEY = (
    "Atlas can't use your ChatGPT subscription: Codex here is signed in with an API key. Run"
    " `codex logout`, then `codex login` and sign in with ChatGPT, or choose another in"
    " Settings › Language."
)
AT_ITS_LIMIT = (
    "Your ChatGPT plan has reached its Codex usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Codex stopped before it finished this turn. Send it again."
OWN_TOOL = (
    "Codex started a tool of its own, which Atlas doesn't allow, so Atlas stopped this turn. Send"
    " it again, or switch back to a key in Settings › Language."
)
FAILURES: dict[str, tuple[str, RunFailure]] = {
    "unauthorized": (NOT_SIGNED_IN, "your_key"),
    "usageLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "rateLimitExceeded": (AT_ITS_LIMIT, "model_busy"),
    "serverOverloaded": (NOT_FINISHED, "model_busy"),
}
AT_THE_PLANS_LIMIT = frozenset({"usageLimitExceeded", "rateLimitExceeded"})
OPENING = "The chat so far, from Atlas's record. Call one tool at a time."
OPENING_PARALLEL = (
    "The chat so far, from Atlas's record. Batch independent read tool calls in parallel when"
    " useful."
)


def opening() -> str:
    return OPENING_PARALLEL if "parallel_subscription_tools" in token_trials() else OPENING


def failure(kind: str | None, sign_in: SignInFolder) -> tuple[str, RunFailure]:
    """What the user reads when Codex's turn failed as `kind` (`error_kind`) says, signed in from
    the folder `sign_in` names, and whose it is to fix (`subscription_choice.failure`)."""
    return subscription_choice.failure("chatgpt", FAILURES, kind, sign_in, NOT_FINISHED)


def refused_words(account: codex_program.Account, sign_in: SignInFolder) -> str | None:
    """What the user reads when Codex isn't signed in with ChatGPT from the folder `sign_in`
    names, which nothing runs on: an API key would bill an account instead of the plan; None when
    it is."""
    match account:
        case "chatgpt":
            return None
        case "signed-out" if sign_in == "atlas":
            return codex_subscription.SIGN_IN_WORDS["atlas-signed-out"]
        case "signed-out":
            return NOT_SIGNED_IN
        case "api-key" if sign_in == "atlas":
            return codex_subscription.SIGN_IN_WORDS["atlas-api-account"]
        case "api-key":
            return ON_AN_API_KEY


def matches_turn(message: JsonObject, thread_id: str, turn_id: str) -> bool:
    """True when `message`'s `threadId` and `turnId` (if present) match the active thread/turn."""
    raw_params = message.get("params")
    if not isinstance(raw_params, dict):
        return True
    params = cast(JsonObject, raw_params)
    msg_thread = params.get("threadId")
    if thread_id and isinstance(msg_thread, str) and msg_thread and msg_thread != thread_id:
        return False
    msg_turn: object = params.get("turnId")
    if msg_turn is None and isinstance(raw_turn := params.get("turn"), dict):
        msg_turn = cast(JsonObject, raw_turn).get("id")
    return not (turn_id and isinstance(msg_turn, str) and msg_turn and msg_turn != turn_id)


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
    """One model call's usage as Codex reports it, at no cost: the user's plan pays for it.

    Codex counts cached and cache-write tokens inside `inputTokens` (matching OpenAI's Responses
    API), so split them out here to preserve `Usage`'s disjoint-bucket contract."""

    def tokens(name: str) -> int:
        value = reported.get(name)
        return value if isinstance(value, int) else 0

    cached = tokens("cachedInputTokens")
    written = tokens("cacheWriteInputTokens")
    return Usage(
        input_tokens=max(0, tokens("inputTokens") - cached - written),
        cached_tokens=cached,
        cache_write_tokens=written,
        output_tokens=tokens("outputTokens"),
        reasoning_tokens=tokens("reasoningOutputTokens"),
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
