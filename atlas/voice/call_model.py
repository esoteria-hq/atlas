"""Voice-call model runners and waterfall routing across API transports, ChatGPT/Codex
subscriptions, and Claude subscriptions."""

from __future__ import annotations

import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from atlas import config
from atlas.config_supplies import at_plan_limit
from atlas.harness import subscription_choice, subscription_waterfall
from atlas.harness.agent import Clock, utc_now
from atlas.harness.code_advisor_pairing import model_family
from atlas.harness.model_errors import ModelError, PlanLimitHit
from atlas.harness.openai_stream_events import (
    ModelReply,
    StreamPart,
    TextDelta,
    ToolCallDone,
)
from atlas.harness.openai_transport import ModelRequest
from atlas.store import code_sessions, model_keys
from atlas.store import sessions as stored_sessions
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SubscriptionName
from atlas.store.sessions import JsonObject, Message, ToolCall
from atlas.voice.call_subscription_runners import (
    ClaudeVoiceRunner,
    CodexVoiceRunner,
    parse_tool_args,
)

_MAX_TOOL_ROUNDS = 3
_FAMILY_ENV_KEY: dict[str, str] = {
    "claude": "ANTHROPIC_API_KEY",
    "openai": "OPENAI_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "kimi": "MOONSHOT_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
}


class VoiceCallModel(Protocol):
    """Streaming LLM interface satisfied by `OpenAITransport` and unit-test fakes."""

    def stream(self, request: ModelRequest) -> AsyncIterator[StreamPart]: ...


type VoiceToolExecutor = Callable[[str, dict[str, Any]], Awaitable[tuple[str, bool]]]
type TextDeltaSink = Callable[[str], Awaitable[None]]


@dataclass(frozen=True)
class VoiceTurnInput:
    """Inputs for one live voice call model turn."""

    instructions: str
    history: list[Message]
    pending_inputs: Sequence[str]
    tools: Sequence[JsonObject]
    execute_tool: VoiceToolExecutor
    on_text_delta: TextDeltaSink


class VoiceTurnRunner(Protocol):
    """Per-call LLM runner that streams spoken text deltas and executes the 5 voice tools."""

    async def run_turn(self, turn_input: VoiceTurnInput) -> str: ...

    def note_interruption(self, note: str) -> None: ...

    async def close(self) -> None: ...


class TransportVoiceRunner:
    """Runs voice turns over a stateless streaming `VoiceCallModel` (`OpenAITransport` or fakes)."""

    def __init__(self, model: VoiceCallModel, call_id: str) -> None:
        self._model = model
        self._call_id = call_id

    def note_interruption(self, note: str) -> None:
        _ = note

    async def close(self) -> None:
        return None

    async def _stream_round(
        self, request: ModelRequest, on_text_delta: TextDeltaSink
    ) -> tuple[str, list[ToolCall]]:
        round_text: list[str] = []
        tool_calls: list[ToolCall] = []
        async for part in self._model.stream(request):
            if isinstance(part, TextDelta) and part.text:
                round_text.append(part.text)
                await on_text_delta(part.text)
            elif isinstance(part, ToolCallDone):
                tool_calls.append(part.call)
            elif isinstance(part, ModelReply):
                if part.text and not round_text:
                    round_text.append(part.text)
                    await on_text_delta(part.text)
                if part.tool_calls and not tool_calls:
                    tool_calls.extend(part.tool_calls)
        return "".join(round_text), tool_calls

    async def run_turn(self, turn_input: VoiceTurnInput) -> str:
        total_spoken: list[str] = []
        for _ in range(_MAX_TOOL_ROUNDS):
            request = ModelRequest(
                instructions=turn_input.instructions,
                history=tuple(turn_input.history),
                effort="low",
                answer_tokens=600,
                tools=tuple(turn_input.tools),
                cache_scope=f"voice-call:{self._call_id}",
                runs_own=True,
            )
            spoken_round, tool_calls = await self._stream_round(request, turn_input.on_text_delta)
            if spoken_round:
                total_spoken.append(spoken_round)
            if not tool_calls:
                return "".join(total_spoken)
            turn_input.history.append(
                Message(role="assistant", content=spoken_round, tool_calls=tuple(tool_calls))
            )
            keep_talking = True
            for call in tool_calls:
                output, more = await turn_input.execute_tool(
                    call.name, parse_tool_args(call.arguments)
                )
                turn_input.history.append(
                    Message(
                        role="tool",
                        content=output,
                        tool_call_id=call.call_id,
                        tool_name=call.name,
                    )
                )
                keep_talking = keep_talking and more
            if not keep_talking:
                return "".join(total_spoken)
        return "".join(total_spoken)


class WaterfallVoiceRunner:
    """Routes live voice turns across connected $0 subscriptions (with failover on plan limits)
    or falls back to Atlas's API transport when no subscription applies."""

    def __init__(
        self,
        database: sqlite3.Connection,
        session_id: str,
        call_id: str,
        fallback_model: VoiceCallModel,
        *,
        clock: Clock = utc_now,
    ) -> None:
        self._database = database
        self._session_id = session_id
        self._call_id = call_id
        self._fallback_model = fallback_model
        self._clock = clock
        self._active_key: str | None = None
        self._active_runner: VoiceTurnRunner | None = None

    def note_interruption(self, note: str) -> None:
        if self._active_runner is not None:
            self._active_runner.note_interruption(note)

    async def close(self) -> None:
        runner, self._active_runner = self._active_runner, None
        self._active_key = None
        if runner is not None:
            await runner.close()

    def _session_override(self) -> str | None:
        found = stored_sessions.find_session(self._database, self._session_id)
        if found is not None and found.model_override and found.model_override.strip():
            return found.model_override.strip()
        bound = code_sessions.get(self._database, self._session_id)
        if bound is not None and bound.model_override and bound.model_override.strip():
            return bound.model_override.strip()
        return None

    def _has_env_key_for(self, model_id: str) -> bool:
        env_key = _FAMILY_ENV_KEY.get(model_family(model_id))
        return bool(env_key and (config.secret(env_key) or "").strip())

    def _override_candidates(
        self,
        override: str,
        connected: tuple[SubscriptionName, ...],
        now: float,
    ) -> tuple[tuple[SubscriptionName, str | None], ...] | None:
        target = subscription_choice.plan_of(override)
        if target is not None and target in connected:
            order: tuple[SubscriptionName, ...] = (
                (target,)
                if at_plan_limit() != "switch"
                else tuple(sorted(connected, key=lambda each: each != target))
            )
            cooldowns = waterfall_store.active_cooldowns(self._database, now=now)
            ready: tuple[SubscriptionName, ...] = tuple(
                name for name in order if name not in cooldowns
            )
            return tuple((name, override if name == target else None) for name in ready)
        own = model_keys.saved(self._database)
        if (own is not None and own.refused_at is None) or self._has_env_key_for(override):
            return ()
        return None

    def _subscription_candidates(self) -> tuple[tuple[SubscriptionName, str | None], ...]:
        connected = subscription_waterfall.connected_subscriptions(self._database)
        if not connected:
            return ()
        now = self._clock().timestamp()
        if (override := self._session_override()) is not None:
            resolved = self._override_candidates(override, connected, now)
            if resolved is not None:
                return resolved
        if subscription_waterfall.all_limited(self._database, now=now):
            if waterfall_store.active_paid_fallback(self._database, now=now) is not None:
                own = model_keys.saved(self._database)
                if own is not None and own.refused_at is None:
                    return ()
            return ()
        ordered = subscription_waterfall.ordered_subscriptions(self._database, now=now)
        return tuple((name, None) for name in ordered)

    async def _use_runner(
        self, key: str, factory: Callable[[], VoiceTurnRunner]
    ) -> VoiceTurnRunner:
        if self._active_runner is not None and self._active_key == key:
            return self._active_runner
        if self._active_runner is not None:
            await self._active_runner.close()
        runner = factory()
        self._active_key = key
        self._active_runner = runner
        return runner

    async def _run_fallback_transport(self, turn_input: VoiceTurnInput) -> str:
        now = self._clock().timestamp()
        if (
            subscription_waterfall.connected_subscriptions(self._database)
            and subscription_waterfall.all_limited(self._database, now=now)
            and waterfall_store.active_paid_fallback(self._database, now=now) is None
        ):
            raise ModelError(
                "Your connected subscription has reached its usage limit for now. "
                "Try again once it resets, or add an AI key in Settings › Language.",
                status=429,
            )
        runner = await self._use_runner(
            "transport", lambda: TransportVoiceRunner(self._fallback_model, self._call_id)
        )
        return await runner.run_turn(turn_input)

    def _build_subscription_runner(
        self, sub_name: SubscriptionName, override: str | None
    ) -> VoiceTurnRunner:
        if sub_name == "chatgpt":
            return CodexVoiceRunner(self._database, clock=self._clock, model_override=override)
        return ClaudeVoiceRunner(self._database, clock=self._clock, model_override=override)

    async def run_turn(self, turn_input: VoiceTurnInput) -> str:
        candidates = self._subscription_candidates()
        if not candidates:
            return await self._run_fallback_transport(turn_input)

        last_error: PlanLimitHit | None = None
        for index, (sub_name, override) in enumerate(candidates):
            key = f"{sub_name}:{override or ''}"
            runner = await self._use_runner(
                key,
                lambda s=sub_name, ov=override: self._build_subscription_runner(s, ov),
            )
            try:
                return await runner.run_turn(turn_input)
            except PlanLimitHit as limited:
                last_error = limited
                await self.close()
                if index + 1 < len(candidates):
                    continue
                raise
        assert last_error is not None
        raise last_error


__all__ = [
    "ClaudeVoiceRunner",
    "CodexVoiceRunner",
    "TextDeltaSink",
    "TransportVoiceRunner",
    "VoiceCallModel",
    "VoiceToolExecutor",
    "VoiceTurnInput",
    "VoiceTurnRunner",
    "WaterfallVoiceRunner",
]
