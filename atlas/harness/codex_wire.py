"""Pure wire-format helpers for Codex app-server turns."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Sequence
from typing import cast

from atlas.harness import (
    codex_program,
    codex_subscription,
    model_markup,
    plan_updates,
    subscription_choice,
    subscription_turn_common,
)
from atlas.harness.claude_history import PromptPart
from atlas.harness.events import RunFailure
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject
from atlas.store.usage import Usage

logger = logging.getLogger(__name__)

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
OPENING = (
    "The chat so far, from Atlas's record. Batch independent read tool calls in parallel when"
    " useful."
)


def opening() -> str:
    return OPENING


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


def join_text(existing: str, added: object) -> str:
    """Join Codex `agentMessage` text onto `existing`, stripping model-internal citation markers."""
    cleaned = model_markup.text_without_dsml(str(added or ""))
    return subscription_turn_common.join_turn_text(existing, cleaned)


def tool_arguments(raw_arguments: object) -> str:
    """Serialize Codex tool-call arguments to JSON with model-internal citation markers stripped."""
    serialized = json.dumps(raw_arguments or {}, ensure_ascii=False)
    return model_markup.json_cleaned(serialized)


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


def rate_limit_reset(
    params: JsonObject,
    *,
    now: float,
    read_resets: Callable[[JsonObject], float | None] = resets_at,
) -> float | None:
    """Future Unix-seconds reset timestamp from an `account/rateLimits/updated` payload, or None."""
    raw = params.get("rateLimits") if "rateLimits" in params else params.get("rate_limits")
    if not isinstance(raw, dict):
        return None
    at = read_resets(cast(JsonObject, raw))
    norm = at / 1000.0 if at is not None and at > 10_000_000_000 else at
    return norm if norm is not None and norm > now else None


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


def log_session_start(codex: codex_program.Opened, model: str, tool_count: int) -> None:
    """Log the Codex subscription session banner and any Codex version notice."""
    logger.info(
        "ChatGPT subscription session: account=%s plan=%s codex=%s model=%s tools=%d"
        " (Atlas's only; Codex's own off: %d)",
        codex.account,
        codex.plan,
        codex.version,
        model,
        tool_count,
        len(codex_program.SWITCHED_OFF),
    )
    if note := codex_program.version_note(codex.version):
        if plan_updates.is_newer(codex.version, codex_program.KNOWN_GOOD):
            logger.debug("%s", note)
        else:
            logger.warning("%s", note)


def offered_tools(tools: object, *, native_web_search: bool) -> list[JsonObject]:
    """Atlas function tools for a Codex thread, omitting duplicate `WebSearch` when native search
    is active."""
    built = function_tools(tools)
    return [t for t in built if t.get("name") != "WebSearch"] if native_web_search else built


def disallowed_started_item(item: JsonObject, *, web_search: bool) -> str | None:
    """Return a log label when `item` is a Codex-owned tool disallowed for this turn, else None."""
    kind = str(item.get("type") or "")
    may = codex_program.CODEX_SEARCH_MAY if web_search else codex_program.CODEX_MAY
    return None if kind in may else codex_program.own_tool_label(item)


def note_meta(
    message: JsonObject,
    *,
    now: float,
    usage_out: list[Usage],
    state: tuple[float | None, str | None],
    read_resets: Callable[[JsonObject], float | None] = resets_at,
) -> tuple[float | None, str | None]:
    """Update usage, rate-limit reset, and error state from a Codex turn notification."""
    current_resets_at, error = state
    match message:
        case {"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {**usage}}}:
            usage_out.append(usage_of(cast(JsonObject, usage.get("last") or {})))
        case {"method": "account/rateLimits/updated", "params": {**params}}:
            current_resets_at = (
                rate_limit_reset(cast(JsonObject, params), now=now, read_resets=read_resets)
                or current_resets_at
            )
        case {"method": "error", "params": {"error": {**err}, "willRetry": False}}:
            error = error_kind(cast(JsonObject, err))
        case _:
            pass
    return current_resets_at, error
