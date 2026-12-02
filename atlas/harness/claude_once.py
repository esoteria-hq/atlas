"""A model call beside a run (a title, a summary, a review, a side model's answer) made on the
user's own Claude subscription: one Claude session with no tools at all, told the request's
instructions and messages, its words returned as the transport's reply. A call that asks for JSON
gets it through Claude Code's structured output; one offered a single answer tool (Auto Review's)
gets that tool's arguments the same way, returned as its call. Usage is kept at no cost, as a run's
turn on Claude keeps it
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md).

Each call starts the user's `claude` program: 0.2 s of a call's 2.6 to 4.9 s, measured on a real
Claude plan on 2026-11-29; the rest is Claude's answer."""

import json
import logging
import tempfile
import uuid
from pathlib import Path
from typing import Any, cast

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    CLINotFoundError,
    ResultMessage,
    SystemMessage,
)
from pydantic import SecretStr

from atlas import paths
from atlas.harness import claude_subscription, claude_turns
from atlas.harness.claude_history import one_shot
from atlas.harness.claude_subscription import NOT_INSTALLED
from atlas.harness.model_errors import ModelError, ModelNotSetUp
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.store.sessions import JsonObject, ToolCall

logger = logging.getLogger(__name__)

# Claude Code's rate and plan limits, as an HTTP status a caller reads as a busy model.
_BUSY = 429


async def reply(
    request: ModelRequest, body: dict[str, Any], claude: Path, token: SecretStr | None
) -> ModelReply:
    """The request's reply from Claude, `claude` the user's own Claude Code, signed in with
    `token` (from `claude setup-token`) when the user pasted one, and `body` the Responses API
    call the request makes (`responses_body`), whose instructions and input Claude is told.

    Raises ModelNotSetUp when Claude Code is gone or isn't signed in, and ModelError for anything
    else that kept Claude from answering: a retryable one when the plan is at its limit."""
    answer = _answer_tool(request)
    schema = _schema(request, answer)
    folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
    instructions = Path(folder.name) / "instructions.md"
    instructions.write_text(str(body["instructions"]), encoding="utf-8")
    model, error, result = "claude", None, None
    try:
        async with claude_turns.open_session(
            _options(instructions, schema, claude, token)
        ) as client:
            await client.query(one_shot(cast(list[JsonObject], body["input"])))
            async for message in client.receive_response():
                match message:
                    case SystemMessage(subtype="init"):
                        model = str(message.data.get("model") or model)
                    case AssistantMessage():
                        model = message.model or model
                        error = message.error or error
                    case ResultMessage():
                        result = message
                    case _:
                        pass
    except CLINotFoundError as gone:
        raise ModelNotSetUp(NOT_INSTALLED, cause="Claude Code is not installed") from gone
    except ClaudeSDKError as failed:
        logger.warning("a call on Claude failed: %s", type(failed).__name__)
        raise ModelError(claude_turns.NOT_FINISHED) from failed
    finally:
        folder.cleanup()
    return _replied(request, result, error, model, answer)


def _replied(
    request: ModelRequest,
    result: ResultMessage | None,
    error: str | None,
    model: str,
    answer: str | None,
) -> ModelReply:
    if result is None or result.is_error or error is not None:
        logger.warning(
            "a call on Claude for %s failed: %s %s",
            request.cache_scope,
            result.subtype if result else "no result",
            error,
        )
        raise _failure(result, error)
    usage = claude_turns.usage_of(result.usage or {})
    if request.output is None and answer is None:
        return ModelReply(model, result.result or "", usage=usage)
    if result.structured_output is None:
        raise ModelError(claude_turns.NOT_FINISHED)
    said = json.dumps(result.structured_output, ensure_ascii=False)
    if answer is None:
        return ModelReply(model, said, usage=usage)
    call = ToolCall(f"claude_{uuid.uuid4().hex}", answer, said)
    return ModelReply(model, "", tool_calls=[call], usage=usage)


def _failure(result: ResultMessage | None, error: str | None) -> ModelError:
    if error == "authentication_failed":
        return ModelNotSetUp(claude_turns.NOT_SIGNED_IN, cause="Claude Code is not signed in")
    if error in ("billing_error", "rate_limit"):
        return ModelError(claude_turns.AT_ITS_LIMIT, status=_BUSY)
    status = result.api_error_status if result else None
    return ModelError(claude_turns.NOT_FINISHED, status=status)


def _answer_tool(request: ModelRequest) -> str | None:
    """The one tool a call may answer with (Auto Review's), or None for a call answered in words:
    one that offers none, or whose tools it may not call (a wrap-up)."""
    if not request.calls_allowed:
        return None
    named = [tool for tool in request.tools if tool.get("type") == "function"]
    return str(named[0]["name"]) if len(named) == 1 else None


def _schema(request: ModelRequest, answer: str | None) -> JsonObject | None:
    if request.output is not None:
        return request.output.schema
    if answer is None:
        return None
    [tool] = [tool for tool in request.tools if tool.get("name") == answer]
    return cast(JsonObject, tool["parameters"])


def _options(
    instructions: Path, schema: JsonObject | None, claude: Path, token: SecretStr | None
) -> ClaudeAgentOptions:
    """The user's own Claude Code with no tools at all, none of the user's settings, connectors or
    MCP servers, nothing kept of the session, and none of the engine's keys, as a run's turn has
    it; JSON through Claude Code's structured output, which takes a second step of its own."""
    return ClaudeAgentOptions(
        system_prompt={"type": "file", "path": str(instructions)},
        tools=[],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=1 if schema is None else 2,
        output_format=None if schema is None else {"type": "json_schema", "schema": schema},
        env=claude_subscription.environment(token),
        extra_args={"no-session-persistence": None},
        cwd=paths.atlas_home(),
        cli_path=claude,
    )
