"""A model call beside a run made on the user's own Claude subscription
(docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md)."""

import asyncio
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

from atlas import config, paths
from atlas.harness import claude_subscription, claude_turns
from atlas.harness.claude_history import one_shot
from atlas.harness.claude_subscription import ClaudeSignIn
from atlas.harness.model_call_limits import Limits
from atlas.harness.model_errors import ModelError, ModelTooSlow, YourKeyNeeded
from atlas.harness.openai_transport import ModelReply, ModelRequest
from atlas.store.sessions import JsonObject, ToolCall

logger = logging.getLogger(__name__)

_BUSY = 429


async def reply(
    request: ModelRequest,
    body: dict[str, Any],
    claude: Path,
    sign_in: ClaudeSignIn,
    *,
    chosen_model: str | None = None,
) -> ModelReply:
    """The request's reply from Claude, `claude` the user's own Claude Code, signed in as `sign_in`
    says (`claude_subscription.signed_in_with`), and `body` the Responses API call the request makes
    (`responses_body`), whose instructions and input Claude is told. Raises YourKeyNeeded when
    Claude Code is gone or isn't signed in, and ModelError for anything else that kept Claude from
    answering: a retryable one when the plan is at its limit."""
    answer = _answer_tool(request)
    schema = _schema(request, answer)
    folder = tempfile.TemporaryDirectory(prefix="atlas-claude-")
    instructions = Path(folder.name) / "instructions.md"
    instructions.write_text(str(body["instructions"]), encoding="utf-8")
    model, error, result = "claude", None, None
    limits = Limits.of(config.execution_policy(), quiet_thinking=True)
    try:
        async with claude_turns.open_session(
            _options(
                instructions,
                schema,
                claude,
                sign_in,
                effort=request.effort,
                chosen_model=chosen_model,
            )
        ) as client:
            await client.query(one_shot(cast(list[JsonObject], body["input"])))
            stream = client.receive_response().__aiter__()
            wait = limits.first_token
            while True:
                try:
                    async with asyncio.timeout(wait):
                        message = await anext(stream)
                except StopAsyncIteration:
                    break
                wait = limits.longest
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
    except TimeoutError as stalled:
        logger.warning("a call on Claude timed out waiting for output")
        raise ModelTooSlow() from stalled
    except CLINotFoundError as gone:
        said = claude_subscription.not_installed(sign_in)
        raise YourKeyNeeded(said, cause="Claude Code is not installed") from gone
    except ClaudeSDKError as failed:
        logger.warning("a call on Claude failed: %s", type(failed).__name__)
        raise ModelError(claude_turns.NOT_FINISHED) from failed
    finally:
        folder.cleanup()
    return _replied(request, result, error, model, answer, sign_in)


def _replied(
    request: ModelRequest,
    result: ResultMessage | None,
    error: str | None,
    model: str,
    answer: str | None,
    sign_in: ClaudeSignIn,
) -> ModelReply:
    if result is None or result.is_error or error is not None:
        logger.warning(
            "a call on Claude for %s failed: %s %s",
            request.cache_scope,
            result.subtype if result else "no result",
            error,
        )
        raise _failure(result, error, sign_in)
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


def _failure(result: ResultMessage | None, error: str | None, sign_in: ClaudeSignIn) -> ModelError:
    said, why = claude_turns.failure(error, sign_in)
    if why == "your_key":
        return YourKeyNeeded(said, cause="Claude Code is not signed in")
    if why == "model_busy":
        return ModelError(said, status=_BUSY)
    status = result.api_error_status if result else None
    return ModelError(said, status=status)


def _answer_tool(request: ModelRequest) -> str | None:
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
    instructions: Path,
    schema: JsonObject | None,
    claude: Path,
    sign_in: ClaudeSignIn,
    *,
    effort: config.Effort,
    chosen_model: str | None = None,
) -> ClaudeAgentOptions:
    return ClaudeAgentOptions(
        model=chosen_model,
        system_prompt={"type": "file", "path": str(instructions)},
        tools=[],
        strict_mcp_config=True,
        setting_sources=[],
        max_turns=1 if schema is None else 2,
        effort=claude_turns.claude_effort(effort),
        output_format=None if schema is None else {"type": "json_schema", "schema": schema},
        env=claude_subscription.environment(sign_in),
        extra_args={"no-session-persistence": None},
        cwd=paths.atlas_home(),
        cli_path=claude,
    )
