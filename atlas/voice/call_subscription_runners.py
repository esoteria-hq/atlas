"""Persistent subscription voice runners: warm ChatGPT/Codex (`codex app-server`) thread and
persistent Claude Agent SDK session with live streaming text deltas and inline voice tools."""

from __future__ import annotations

import asyncio
import contextlib
import importlib.util
import json
import sqlite3
import tempfile
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

from atlas import config
from atlas.harness import (
    claude_history,
    claude_subscription,
    codex_program,
    codex_subscription,
    codex_wire,
    subscription_choice,
)
from atlas.harness.agent import Clock, utc_now
from atlas.harness.codex_app_server import CodexBroke
from atlas.harness.model_call_limits import Limits
from atlas.harness.model_errors import ModelError, ModelTooSlow, PlanLimitHit, YourKeyNeeded
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SignInFolder
from atlas.store.sessions import JsonObject, Message

if TYPE_CHECKING:
    from atlas.harness import claude_turn_helpers
    from atlas.voice.call_model import VoiceToolExecutor, VoiceTurnInput

_INTERRUPT_DRAIN_SECONDS = 1.5


def parse_tool_args(raw: object) -> dict[str, Any]:
    """Decode JSON or dict tool arguments safely for voice-call tools."""
    if isinstance(raw, dict):
        return cast(dict[str, Any], raw)
    if not isinstance(raw, str):
        return {}
    try:
        parsed = json.loads(raw)
        return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}
    except ValueError:
        return {}


def _compose_turn_input(
    pending_interruption: str | None,
    pending_inputs: Sequence[str],
    history: Sequence[Message],
) -> str:
    """Build the incremental prompt sent to a stateful Codex/Claude voice session."""
    parts: list[str] = []
    if pending_interruption:
        parts.append(pending_interruption)
    if pending_inputs:
        parts.extend(item for item in pending_inputs if item.strip())
    elif history:
        last = history[-1].content or ""
        if last.strip():
            parts.append(last.strip())
    return "\n".join(parts).strip()


@dataclass
class _CodexTurnState:
    spoken_chunks: list[str]
    saw_delta: bool = False
    last_error: str | None = None
    resets_at: float | None = None


class CodexVoiceRunner:
    """Runs live voice turns on one persistent warm `codex app-server` thread with dynamic tools."""

    def __init__(
        self,
        database: sqlite3.Connection,
        *,
        clock: Clock = utc_now,
        model_override: str | None = None,
    ) -> None:
        self._database = database
        self._clock = clock
        self._model_override = model_override
        self._stack: contextlib.AsyncExitStack | None = None
        self._folder: tempfile.TemporaryDirectory[str] | None = None
        self._opened: codex_program.Opened | None = None
        self._thread_id: str | None = None
        self._sign_in: SignInFolder = codex_subscription.signed_in_with(database)
        self._pending_interruption: str | None = None
        self._tool_names: set[str] = set()

    def note_interruption(self, note: str) -> None:
        self._pending_interruption = note

    async def close(self) -> None:
        stack, self._stack = self._stack, None
        folder, self._folder = self._folder, None
        self._opened = None
        self._thread_id = None
        if stack is not None:
            with contextlib.suppress(Exception):
                await stack.aclose()
        if folder is not None:
            with contextlib.suppress(OSError):
                folder.cleanup()

    async def _ensure_thread(self, instructions: str, tools: Sequence[JsonObject]) -> None:
        if self._opened is not None and self._thread_id is not None:
            return
        self._sign_in = codex_subscription.signed_in_with(self._database)
        codex = codex_subscription.users_codex()
        if codex is None:
            raise YourKeyNeeded(
                codex_subscription.not_installed(self._sign_in),
                cause="Codex is not installed",
            )
        if subscription_choice.atlas_folder_gone("chatgpt", self._sign_in):
            raise YourKeyNeeded(
                codex_subscription.SIGN_IN_WORDS["atlas-signed-out"],
                cause="Atlas's own Codex folder is gone",
            )
        chosen_sub = waterfall_store.subscription_for(self._database, "chatgpt")
        chosen_model = self._model_override or (chosen_sub.model if chosen_sub else None)
        folder = codex_subscription.work_folder()
        stack = contextlib.AsyncExitStack()
        try:
            opened = await stack.enter_async_context(
                codex_program.opened(
                    codex,
                    Path(folder.name),
                    self._sign_in,
                    chosen_model=chosen_model,
                    effort="low",
                )
            )
            if (words := codex_wire.refused_words(opened.account, self._sign_in)) is not None:
                raise YourKeyNeeded(words, cause=f"Codex is signed in as {opened.account}")
            fn_tools = codex_wire.function_tools(list(tools))
            self._tool_names = {str(tool["name"]) for tool in fn_tools}
            dynamic = [codex_wire.dynamic_tool(tool) for tool in fn_tools]
            thread_id, _model = await codex_program.start_thread(opened, dynamic, instructions)
        except BaseException:
            with contextlib.suppress(Exception):
                await stack.aclose()
            with contextlib.suppress(OSError):
                folder.cleanup()
            raise
        self._stack = stack
        self._folder = folder
        self._opened = opened
        self._thread_id = thread_id

    async def _interrupt_turn(self, turn_id: str) -> None:
        if self._opened is None or self._thread_id is None:
            return
        connection = self._opened.connection
        try:
            await connection.ask("turn/interrupt", {"threadId": self._thread_id, "turnId": turn_id})
            async with asyncio.timeout(_INTERRUPT_DRAIN_SECONDS):
                while True:
                    msg = await connection.next()
                    if msg is None:
                        await self.close()
                        return
                    if msg.get("method") == "turn/completed" and codex_wire.matches_turn(
                        msg, self._thread_id, turn_id
                    ):
                        return
        except Exception:  # noqa: BLE001 - reset broken Codex process after failed interrupt
            await self.close()

    async def _handle_tool_call(
        self, req_id: object, params: JsonObject, execute_tool: VoiceToolExecutor
    ) -> None:
        assert self._opened is not None
        connection = self._opened.connection
        name = str(params.get("tool") or "")
        if name not in self._tool_names or params.get("namespace"):
            await connection.answer(
                req_id,
                codex_wire.tool_answer("Only Atlas's voice tools work here.", success=False),
            )
            return
        output, _keep = await execute_tool(name, parse_tool_args(params.get("arguments")))
        await connection.answer(req_id, codex_wire.tool_answer(output, success=True))

    def _finish_codex_turn(self, turn: JsonObject, state: _CodexTurnState) -> str:
        if turn.get("status") != "failed":
            waterfall_store.clear_cooldown(self._database, "chatgpt")
            return "".join(state.spoken_chunks)
        err_obj = turn.get("error")
        kind = (
            codex_wire.error_kind(cast(JsonObject, err_obj))
            if isinstance(err_obj, dict)
            else state.last_error
        )
        said, _why = codex_wire.failure(kind, self._sign_in)
        if kind in codex_wire.AT_THE_PLANS_LIMIT:
            waterfall_store.record_cooldown(
                self._database,
                "chatgpt",
                now=self._clock().timestamp(),
                resets_at=state.resets_at,
                reason="rate_limit",
            )
            raise PlanLimitHit(said, resets_at=state.resets_at)
        raise ModelError(said)

    async def _emit_agent_delta(
        self, params: dict[str, Any], turn_input: VoiceTurnInput, state: _CodexTurnState
    ) -> None:
        raw_delta = (
            params.get("delta") if isinstance(params.get("delta"), str) else params.get("text")
        )
        if isinstance(raw_delta, str) and raw_delta:
            state.saw_delta = True
            state.spoken_chunks.append(raw_delta)
            await turn_input.on_text_delta(raw_delta)

    async def _emit_agent_completed(
        self, item: dict[str, Any], turn_input: VoiceTurnInput, state: _CodexTurnState
    ) -> None:
        text = str(item.get("text") or "")
        if text and not state.saw_delta:
            state.spoken_chunks.append(text)
            await turn_input.on_text_delta(text)
        state.saw_delta = False

    async def _dispatch_message(
        self,
        message: JsonObject,
        turn_id: str,
        turn_input: VoiceTurnInput,
        state: _CodexTurnState,
    ) -> str | None:
        assert self._opened is not None
        match message:
            case {"method": "item/agentMessage/delta", "params": {**params}}:
                await self._emit_agent_delta(params, turn_input, state)
            case {
                "method": "item/completed",
                "params": {"item": {"type": "agentMessage", **item}},
            }:
                await self._emit_agent_completed(item, turn_input, state)
            case {"method": "item/tool/call", "id": req_id, "params": {**params}}:
                state.saw_delta = False
                await self._handle_tool_call(
                    req_id, cast(JsonObject, params), turn_input.execute_tool
                )
            case {"method": str(), "id": _}:
                await codex_program.decline(self._opened, message)
            case {
                "method": "item/started",
                "params": {"item": {"type": str() as kind}},
            } if kind not in codex_program.CODEX_MAY:
                await self._interrupt_turn(turn_id)
                raise ModelError(codex_wire.OWN_TOOL)
            case {"method": "account/rateLimits/updated", "params": {**params}}:
                state.resets_at = (
                    codex_wire.rate_limit_reset(
                        cast(JsonObject, params),
                        now=self._clock().timestamp(),
                        read_resets=codex_wire.resets_at,
                    )
                    or state.resets_at
                )
            case {"method": "error", "params": {"error": {**err}, "willRetry": False}}:
                state.last_error = codex_wire.error_kind(cast(JsonObject, err))
            case {"method": "turn/completed", "params": {"turn": {**turn}}}:
                return self._finish_codex_turn(cast(JsonObject, turn), state)
            case _:
                pass
        return None

    async def _prepare_codex(self, turn_input: VoiceTurnInput) -> None:
        try:
            await self._ensure_thread(turn_input.instructions, turn_input.tools)
        except OSError as error:
            raise YourKeyNeeded(
                codex_subscription.not_installed(self._sign_in),
                cause="Codex is not installed",
            ) from error
        except CodexBroke as error:
            await self.close()
            raise ModelError(codex_wire.NOT_FINISHED) from error

    async def _stream_codex_turn(
        self, prompt_text: str, turn_input: VoiceTurnInput
    ) -> tuple[str, str]:
        assert self._opened is not None and self._thread_id is not None
        connection = self._opened.connection
        thread_id = self._thread_id
        started = await connection.request(
            "turn/start",
            {"threadId": thread_id, "input": codex_wire.turn_inputs([prompt_text])},
        )
        turn_id = str(cast(JsonObject, started.get("turn") or {}).get("id") or "")
        state = _CodexTurnState(spoken_chunks=[])
        limits = Limits.of(config.execution_policy(), quiet_thinking=True)
        wait = limits.first_token
        try:
            while True:
                async with asyncio.timeout(wait):
                    message = await connection.next()
                if message is None:
                    await self.close()
                    raise ModelError(codex_wire.NOT_FINISHED)
                if "id" not in message and not codex_wire.matches_turn(message, thread_id, turn_id):
                    continue
                wait = limits.longest
                done = await self._dispatch_message(message, turn_id, turn_input, state)
                if done is not None:
                    return turn_id, done
        except asyncio.CancelledError:
            if turn_id:
                await self._interrupt_turn(turn_id)
            raise

    async def run_turn(self, turn_input: VoiceTurnInput) -> str:
        prompt_text = _compose_turn_input(
            self._pending_interruption, turn_input.pending_inputs, turn_input.history
        )
        self._pending_interruption = None
        if not prompt_text:
            return ""
        await self._prepare_codex(turn_input)
        try:
            _turn_id, spoken = await self._stream_codex_turn(prompt_text, turn_input)
        except TimeoutError as error:
            await self.close()
            raise ModelTooSlow() from error
        except CodexBroke as error:
            await self.close()
            raise ModelError(codex_wire.NOT_FINISHED) from error
        else:
            return spoken


@dataclass
class _ClaudeTurnState:
    spoken_chunks: list[str]
    saw_stream_delta: bool = False
    last_error: str | None = None
    resets_at: float | None = None


class ClaudeVoiceRunner:
    """Runs live voice turns on one persistent Claude Agent SDK session with MCP tools."""

    def __init__(
        self,
        database: sqlite3.Connection,
        *,
        clock: Clock = utc_now,
        model_override: str | None = None,
    ) -> None:
        self._database = database
        self._clock = clock
        self._model_override = model_override
        self._folder: tempfile.TemporaryDirectory[str] | None = None
        self._client: claude_turn_helpers.ClaudeClient | None = None
        self._sign_in: claude_subscription.ClaudeSignIn = claude_subscription.signed_in_with(
            database
        )
        self._pending_interruption: str | None = None
        self._active_executor: VoiceToolExecutor | None = None
        self._tool_names: set[str] = set()

    def note_interruption(self, note: str) -> None:
        self._pending_interruption = note

    async def close(self) -> None:
        client, self._client = self._client, None
        folder, self._folder = self._folder, None
        self._active_executor = None
        if client is not None:
            with contextlib.suppress(Exception):
                await client.__aexit__(None, None, None)
        if folder is not None:
            with contextlib.suppress(OSError):
                folder.cleanup()

    def _resolve_claude_program(self) -> Path:
        if importlib.util.find_spec("claude_agent_sdk") is None:
            raise YourKeyNeeded(
                claude_subscription.NO_AGENT_SDK, cause="claude_agent_sdk is not installed"
            )
        self._sign_in = claude_subscription.signed_in_with(self._database)
        claude = claude_subscription.users_claude()
        if claude is None:
            raise YourKeyNeeded(
                claude_subscription.not_installed(self._sign_in),
                cause="Claude Code is not installed",
            )
        if subscription_choice.atlas_folder_gone("claude", self._sign_in):
            raise YourKeyNeeded(
                claude_subscription.SIGN_IN_WORDS["atlas-signed-out"],
                cause="Atlas's own Claude Code folder is gone",
            )
        return claude

    def _build_claude_options(
        self, claude: Path, folder: Path, instructions: str, tools: Sequence[JsonObject]
    ) -> Any:
        from claude_agent_sdk import (
            ClaudeAgentOptions,
            PermissionResultAllow,
            PermissionResultDeny,
            SdkMcpTool,
            create_sdk_mcp_server,
        )

        fn_tools = claude_history.function_tools(list(tools))
        self._tool_names = {str(tool["name"]) for tool in fn_tools}

        def _make_handler(tool_name: str) -> Callable[[dict[str, Any]], Awaitable[dict[str, Any]]]:
            async def _handle(args: dict[str, Any]) -> dict[str, Any]:
                executor = self._active_executor
                if executor is None:
                    return {
                        "content": [{"type": "text", "text": json.dumps({"error": "call ended"})}]
                    }
                output, _keep = await executor(tool_name, args)
                return {"content": [{"type": "text", "text": output}]}

            return _handle

        mcp_tools = [
            SdkMcpTool(
                name=str(tool["name"]),
                description=str(tool.get("description") or ""),
                input_schema=claude_history.tool_schema(tool.get("parameters")),
                handler=_make_handler(str(tool["name"])),
            )
            for tool in fn_tools
        ]
        allowed_mcp = {f"{claude_history.ATLAS_TOOLS}{name}" for name in self._tool_names}

        async def _can_use_tool(
            tool_name: str, _tool_input: dict[str, Any], _context: Any
        ) -> PermissionResultAllow | PermissionResultDeny:
            if tool_name in allowed_mcp:
                return PermissionResultAllow()
            return PermissionResultDeny(message="Only Atlas's voice tools work here.")

        chosen_sub = waterfall_store.subscription_for(self._database, "claude")
        chosen_model = self._model_override or (chosen_sub.model if chosen_sub else None)
        instructions_path = folder / "instructions.md"
        instructions_path.write_text(instructions, encoding="utf-8")
        return ClaudeAgentOptions(
            model=chosen_model,
            effort=claude_history.claude_effort("low"),
            system_prompt={"type": "file", "path": str(instructions_path)},
            mcp_servers={"atlas": create_sdk_mcp_server("atlas", tools=mcp_tools)},
            tools=[],
            strict_mcp_config=True,
            setting_sources=[],
            can_use_tool=_can_use_tool,
            include_partial_messages=True,
            env=claude_subscription.environment(self._sign_in),
            extra_args={"no-session-persistence": None},
            cwd=folder,
            cli_path=claude,
        )

    async def _ensure_client(self, instructions: str, tools: Sequence[JsonObject]) -> None:
        if self._client is not None:
            return
        claude = self._resolve_claude_program()
        from atlas.harness import claude_turns

        folder = tempfile.TemporaryDirectory(prefix="atlas-voice-claude-")
        options = self._build_claude_options(claude, Path(folder.name), instructions, tools)
        client = claude_turns.open_session(options)
        try:
            await client.__aenter__()
        except BaseException:
            with contextlib.suppress(OSError):
                folder.cleanup()
            raise
        self._folder = folder
        self._client = client

    async def _consume_claude_stream_event(
        self, raw_event: object, turn_input: VoiceTurnInput, state: _ClaudeTurnState
    ) -> None:
        if not isinstance(raw_event, dict):
            return
        event = cast(dict[str, object], raw_event)
        if event.get("type") != "content_block_delta":
            return
        raw_delta = event.get("delta")
        if not isinstance(raw_delta, dict):
            return
        delta = cast(dict[str, object], raw_delta)
        raw_text = delta.get("text")
        if delta.get("type") == "text_delta" and isinstance(raw_text, str) and raw_text:
            state.saw_stream_delta = True
            state.spoken_chunks.append(raw_text)
            await turn_input.on_text_delta(raw_text)

    async def _consume_claude_assistant(
        self, message: Any, turn_input: VoiceTurnInput, state: _ClaudeTurnState
    ) -> None:
        from claude_agent_sdk import TextBlock

        if message.error:
            state.last_error = message.error
        if not state.saw_stream_delta:
            for block in message.content:
                if isinstance(block, TextBlock) and block.text:
                    state.spoken_chunks.append(block.text)
                    await turn_input.on_text_delta(block.text)
        state.saw_stream_delta = False

    def _finish_claude_result(self, message: Any, state: _ClaudeTurnState) -> str:
        if not message.is_error:
            waterfall_store.clear_cooldown(self._database, "claude")
            return "".join(state.spoken_chunks)
        from atlas.harness import claude_turn_helpers

        said, _why = claude_turn_helpers.failure(state.last_error, self._sign_in)
        if state.last_error in ("rate_limit", "billing_error"):
            waterfall_store.record_cooldown(
                self._database,
                "claude",
                now=self._clock().timestamp(),
                resets_at=state.resets_at,
                reason="rate_limit",
            )
            raise PlanLimitHit(said, resets_at=state.resets_at)
        raise ModelError(said)

    async def _handle_claude_message(
        self, message: object, turn_input: VoiceTurnInput, state: _ClaudeTurnState
    ) -> str | None:
        from claude_agent_sdk import AssistantMessage, RateLimitEvent, ResultMessage
        from claude_agent_sdk.types import StreamEvent

        if isinstance(message, StreamEvent):
            await self._consume_claude_stream_event(message.event, turn_input, state)
            return None
        if isinstance(message, RateLimitEvent):
            if message.rate_limit_info.resets_at is not None:
                state.resets_at = float(message.rate_limit_info.resets_at)
            return None
        if isinstance(message, AssistantMessage):
            await self._consume_claude_assistant(message, turn_input, state)
            return None
        if isinstance(message, ResultMessage):
            return self._finish_claude_result(message, state)
        return None

    async def run_turn(self, turn_input: VoiceTurnInput) -> str:
        prompt_text = _compose_turn_input(
            self._pending_interruption, turn_input.pending_inputs, turn_input.history
        )
        self._pending_interruption = None
        if not prompt_text:
            return ""
        from claude_agent_sdk import ClaudeSDKError, CLINotFoundError

        from atlas.harness import claude_turn_helpers

        try:
            await self._ensure_client(turn_input.instructions, turn_input.tools)
        except CLINotFoundError as error:
            raise YourKeyNeeded(
                claude_subscription.not_installed(self._sign_in),
                cause="Claude Code is not installed",
            ) from error
        except ClaudeSDKError as error:
            await self.close()
            raise ModelError(claude_turn_helpers.NOT_FINISHED) from error

        assert self._client is not None
        self._active_executor = turn_input.execute_tool
        state = _ClaudeTurnState(spoken_chunks=[])
        limits = Limits.of(config.execution_policy(), quiet_thinking=True)
        try:
            await self._client.query(prompt_text)
            async with asyncio.timeout(limits.longest):
                async for message in self._client.receive_response():
                    done = await self._handle_claude_message(message, turn_input, state)
                    if done is not None:
                        return done
        except asyncio.CancelledError:
            with contextlib.suppress(Exception):
                await self._client.interrupt()
            raise
        except TimeoutError as error:
            await self.close()
            raise ModelTooSlow() from error
        except ClaudeSDKError as error:
            await self.close()
            raise ModelError(claude_turn_helpers.NOT_FINISHED) from error
        finally:
            self._active_executor = None
        return "".join(state.spoken_chunks)
