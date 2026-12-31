"""Claude Agent SDK tool registration and turn-completion helpers for `claude_turns`."""

from __future__ import annotations

import logging
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Any, Protocol, Self, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    Message,
    ResultMessage,
    SdkMcpTool,
    ServerToolResultBlock,
    ServerToolUseBlock,
    TextBlock,
    ToolResultBlock,
    ToolUseBlock,
    create_sdk_mcp_server,
)
from mcp.types import ToolAnnotations

from atlas import paths
from atlas.harness import claude_subscription, plan_limit, subscription_choice
from atlas.harness.claude_history import ATLAS_TOOLS, claude_effort, function_tools, tool_schema
from atlas.harness.events import MessageComplete, RunFailure
from atlas.harness.model_errors import PlanLimitFailover
from atlas.harness.subscription_turn_common import (
    SubscriptionCodeState,
    TurnText,
    should_redirect_on_finish,
    steps_left,
)
from atlas.harness.warm_chat_sessions import (
    ClaudeSessionBridge,
    ClaudeWarmKey,
    json_digest,
    sign_in_digest,
    text_digest,
)
from atlas.store import model_holds
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.usage import Usage
from atlas.tools.registry import parallel_safe

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

logger = logging.getLogger(__name__)

NOT_SIGNED_IN = (
    "Atlas can't use your Claude subscription: Claude Code isn't signed in. Run `claude` once to"
    " sign in, or choose another in Settings › Language."
)
AT_ITS_LIMIT = (
    "Your Claude plan has reached its usage limit for now. Send this again once it resets."
)
NOT_FINISHED = "Claude stopped before it finished this turn. Send it again."
_FAILURES: dict[str, tuple[str, RunFailure]] = {
    "authentication_failed": (NOT_SIGNED_IN, "your_key"),
    "billing_error": (AT_ITS_LIMIT, "model_busy"),
    "rate_limit": (AT_ITS_LIMIT, "model_busy"),
}


def failure(error: str | None, sign_in: claude_subscription.ClaudeSignIn) -> tuple[str, RunFailure]:
    """What the user reads when Claude's turn failed as its `error` says, signed in as `sign_in`
    says, and whose it is to fix (`subscription_choice.failure`)."""
    return subscription_choice.failure("claude", _FAILURES, error, sign_in, NOT_FINISHED)


class ClaudeClient(Protocol):
    """What the runner needs of the SDK's `ClaudeSDKClient`: a session it opens and closes, the
    first message sent, and the messages of the turn that answers it."""

    async def __aenter__(self) -> Self: ...

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None: ...

    async def query(self, prompt: str | AsyncIterable[dict[str, Any]]) -> None: ...

    async def interrupt(self) -> None: ...

    def receive_response(self) -> AsyncIterator[Message]: ...


def claude_warm_key(
    run: RunContext,
    spec: ClaudeOptionsSpec,
    body: dict[str, object],
) -> ClaudeWarmKey:
    """Identity key for pooling warm Claude Code sessions across interactive turns."""
    return ClaudeWarmKey(
        claude=spec.claude,
        sign_in_key=sign_in_digest(spec.sign_in),
        model=spec.chosen_model,
        effort=claude_effort(run.effort),
        instructions_sha256=text_digest(str(body["instructions"])),
        tools_sha256=json_digest(function_tools(run.tools)),
        cwd=paths.atlas_home(),
        native_web_search=spec.native_web_search,
    )


def offered_tool_names(raw_tools: object, *, native_web_search: bool) -> set[str]:
    """Tool names exposed on Atlas's MCP server for a Claude subscription turn."""
    return {
        str(tool["name"])
        for tool in function_tools(raw_tools)
        if not (native_web_search and tool.get("name") == "WebSearch")
    }


def _claude_mcp_tools(
    raw_tools: object,
    handler_for: Callable[[str], Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]],
    *,
    exclude: frozenset[str] = frozenset(),
) -> list[SdkMcpTool[Any]]:
    """Build Atlas's in-process MCP tools for Claude Code, marking unconditionally read-only tools
    with `readOnlyHint=True` so Claude Code schedules them concurrently."""
    built: list[SdkMcpTool[Any]] = []
    for tool in function_tools(raw_tools):
        name = str(tool["name"])
        if name in exclude:
            continue
        annotations = ToolAnnotations(read_only_hint=True) if parallel_safe(name, {}) else None
        built.append(
            SdkMcpTool(
                name=name,
                description=str(tool.get("description") or ""),
                input_schema=tool_schema(tool.get("parameters")),
                handler=handler_for(name),
                annotations=annotations,
            )
        )
    return built


def log_session(began: dict[str, Any]) -> None:
    offered = cast(list[object], began.get("tools") or [])
    others = [str(name) for name in offered if not str(name).startswith(ATLAS_TOOLS)]
    logger.info(
        "Claude subscription session: apiKeySource=%s model=%s tools=%d not Atlas's=%s",
        began.get("apiKeySource"),
        began.get("model"),
        len(offered),
        others,
    )


def note_signed_out(run: RunContext, said: str) -> None:
    model_holds.noted(
        run.connection,
        said,
        cause="claude sign-in",
        now=run.now(),
        raises=True,
        kind="subscription_auth",
    )


# Has Claude Code ask Anthropic for a tool's input as Claude writes it. That is its documented
# default on a plan, but 2.1.358 left it off in an offline run against a stand-in.
_AS_WRITTEN = {"CLAUDE_CODE_ENABLE_FINE_GRAINED_TOOL_STREAMING": "1"}


def _streams_sends(run: RunContext) -> bool:
    """Whether the run's messages show as Claude writes them, as on a key (`loop._reply_events`)."""
    return run.speaks and run.answer_filter is None


def streams_answer(run: RunContext) -> bool:
    """Whether the run is a "Start a new chat" chat answering the user, whose plain text shows as
    Claude writes it, as on a key."""
    info = run.tool_context.run
    return info.kind.name == "direct_chat" and info.trigger == "chat" and run.answer_filter is None


@dataclass(frozen=True)
class ClaudeOptionsSpec:
    """Inputs for building a `ClaudeAgentOptions` for one Atlas session."""

    chosen_model: str | None
    step_cap: int
    sign_in: claude_subscription.ClaudeSignIn
    claude: Path
    native_web_search: bool = False


def build_agent_options(
    run: RunContext,
    instructions: Path,
    bridge: ClaudeSessionBridge,
    spec: ClaudeOptionsSpec,
) -> ClaudeAgentOptions:
    """Build `ClaudeAgentOptions` with read-only MCP annotations enabled."""
    excluded: frozenset[str] = frozenset({"WebSearch"}) if spec.native_web_search else frozenset()
    tools = _claude_mcp_tools(run.tools, bridge.handler, exclude=excluded)
    builtin_tools = ["WebSearch"] if spec.native_web_search else []
    streams = _streams_sends(run)
    return ClaudeAgentOptions(
        model=spec.chosen_model,
        effort=claude_effort(run.effort),
        system_prompt={"type": "file", "path": str(instructions)},
        mcp_servers={"atlas": create_sdk_mcp_server("atlas", tools=tools)},
        tools=builtin_tools,
        include_partial_messages=streams or streams_answer(run),
        strict_mcp_config=True,
        setting_sources=[],
        can_use_tool=bridge.may_use,
        hooks={"PreToolUse": [HookMatcher(hooks=[bridge.pre_tool_use])]},
        max_turns=None if run.tool_context.run.kind.own_conversation else spec.step_cap,
        env=claude_subscription.environment(spec.sign_in) | (_AS_WRITTEN if streams else {}),
        extra_args={"no-session-persistence": None},
        cwd=paths.atlas_home(),
        cli_path=spec.claude,
    )


@dataclass(frozen=True)
class FinishContext:
    """Turn-end context needed to classify a completed or failed Claude turn."""

    error: str | None
    sign_in: claude_subscription.ClaudeSignIn
    resets_at: float | None
    allow_failover: bool
    reused_warm: bool
    total: Usage
    at_its_limit: str
    failure_for: Callable[[str | None, claude_subscription.ClaudeSignIn], tuple[str, RunFailure]]
    code_state: SubscriptionCodeState | None = None


@dataclass(frozen=True)
class FinishDecision:
    """Outcome of classifying a finished Claude turn."""

    ending: MessageComplete | None = None
    spent: bool = False
    redirected: bool = False
    response_done: bool = False


def classify_finished(
    run: RunContext,
    result: ResultMessage | None,
    words: str,
    *,
    to_type: bool | None,
    ctx: FinishContext,
) -> FinishDecision:
    """Classify the end of a Claude subscription turn after saving any final text."""
    if result is not None and result.subtype == "error_max_turns":
        return FinishDecision(spent=not (ctx.reused_warm and steps_left(run) > 0))
    failed = result is not None and result.is_error
    if ctx.error in ("rate_limit", "billing_error"):
        waterfall_store.record_cooldown(
            run.connection,
            "claude",
            now=run.now(),
            resets_at=ctx.resets_at,
            reason=ctx.error,
        )
        if ctx.allow_failover:
            raise PlanLimitFailover("claude", ctx.resets_at, ctx.total)
        model_holds.noted(
            run.connection,
            ctx.at_its_limit,
            cause="claude plan limit",
            now=run.now(),
            raises=True,
            kind="plan_limit",
            resets_at=ctx.resets_at,
        )
        if ctx.error == "rate_limit" and (
            waiting := plan_limit.waits(
                run, ctx.total, PlanLimit("Claude", ctx.at_its_limit, ctx.resets_at)
            )
        ):
            logger.info("Claude's plan is at its usage limit until %s", ctx.resets_at)
            return FinishDecision(ending=waiting)
    if failed or ctx.error is not None:
        said, why = ctx.failure_for(ctx.error, ctx.sign_in)
        if why == "your_key":
            model_holds.noted(
                run.connection,
                said,
                cause="claude sign-in",
                now=run.now(),
                raises=True,
                kind="subscription_auth",
            )
        logger.warning("Claude's turn failed: %s %s", result.subtype if result else "", ctx.error)
        return FinishDecision(
            ending=MessageComplete("error", "", said, usage=ctx.total, reason=why)
        )
    if (
        should_redirect_on_finish(run, words, ctx.code_state)
        if ctx.code_state is not None
        else (run.control.has_corrections and not run.control.stop_requested)
    ):
        return FinishDecision(redirected=True, response_done=True)
    return FinishDecision(
        ending=MessageComplete("complete", words, usage=ctx.total, to_type=to_type)
    )


def collect_assistant_blocks(
    message: AssistantMessage,
    words: TurnText,
    seen: set[str],
    previous_message_id: str | None,
) -> bool:
    """Append text and record tool boundaries from one Claude `AssistantMessage`, returning
    whether any `ToolUseBlock` appeared in `message.content`."""
    if previous_message_id is not None and message.message_id != previous_message_id:
        words.break_paragraph()
    saw_tool = False
    for block in message.content:
        if isinstance(block, TextBlock):
            words.append(block.text)
        elif isinstance(block, ToolUseBlock):
            seen.add(block.id)
            words.break_paragraph()
            saw_tool = True
        elif isinstance(block, ServerToolUseBlock | ToolResultBlock | ServerToolResultBlock):
            words.break_paragraph()
    return saw_tool
