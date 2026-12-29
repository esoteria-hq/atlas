"""Full-duplex live voice call session: turns incoming 16 kHz PCM audio into STT utterances,
runs the fast 5-tool voice agent over Atlas's configured LLM transport, streams 24 kHz PCM speech
output via local Kokoro-82M / TTS server / Deepgram, handles barge-in interruption, and bridges
`send_task` / `work_landed` with the session's main Atlas agent."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import sqlite3
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any, Literal

from atlas import config_voice
from atlas.config import rep_name, rep_timezone
from atlas.harness.agent import Clock, utc_now
from atlas.local_tts import LocalTtsDownloads
from atlas.store.sessions import Message, ToolCall
from atlas.tts_models import DeepgramTtsChoice, LocalTtsChoice, ServerTtsChoice, TtsChoice
from atlas.voice.call_bridge import (
    ConversationSearch,
    SearchScope,
    TurnInterruption,
    VoiceCallNudge,
    VoiceCallRecord,
    VoiceCallRegistry,
    VoiceCallTurn,
    WakeMainAgent,
    notify_call_ended,
    recall_recent_chat,
    relay_task_to_main_agent,
    resolve_call_identity,
    save_call_record,
    search_conversations,
)
from atlas.voice.call_ear import CALL_INPUT_SAMPLE_RATE, CallAudioGate
from atlas.voice.call_model import (
    TransportVoiceRunner,
    VoiceTurnInput,
    VoiceTurnRunner,
)
from atlas.voice.call_model import (
    VoiceCallModel as VoiceCallModel,
)
from atlas.voice.call_prompt import (
    VOICE_RECEIPT_INSTRUCTION,
    CallPersona,
    build_call_instructions,
    voice_call_tools,
)
from atlas.voice.call_tts import (
    CALL_PCM_BYTES_PER_MS,
    CALL_TTS_SAMPLE_RATE,
    CallTtsConfig,
    split_heard_remainder,
    stream_speech_pcm,
)
from atlas.voice.speak import SpeakUnavailable
from atlas.voice.stt import SpeechStream, SpeechToText, SpeechToTextUnavailable, spoken

logger = logging.getLogger(__name__)

_ENDPOINT_SILENCE_S = 0.65
_PAUSE_MERGE_WINDOW_MS = 5_000
_NOISE_TAG = re.compile(r"\s*\[[^\]]*\]\s*")
_MULTISPACE = re.compile(r"\s+")

type CallStateName = Literal["connecting", "listening", "thinking", "speaking", "muted", "ended"]

type TtsStreamFn = Callable[[AsyncIterator[str], CallTtsConfig], AsyncIterator[bytes]]
type EventEmit = Callable[[dict[str, Any]], Awaitable[None]]
type AudioEmit = Callable[[bytes], Awaitable[None]]


def _clean_caller_transcript(text: str) -> str:
    """Drop bracketed noise tags (`[noise]`, `[laughter]`) and normalize whitespace."""
    return _MULTISPACE.sub(" ", _NOISE_TAG.sub(" ", text)).strip()


def _resolve_tts_choice(voice: str | None) -> TtsChoice:
    base = config_voice.tts_choice()
    if not voice or not voice.strip():
        return base
    cleaned = voice.strip()
    match base:
        case LocalTtsChoice():
            return replace(base, voice=cleaned)
        case ServerTtsChoice():
            return replace(base, voice=cleaned)
        case DeepgramTtsChoice():
            return replace(base, voice=cleaned)


@dataclass(frozen=True)
class VoiceCallOptions:
    """Per-call startup options from `VoiceCallStart`."""

    call_id: str
    session_id: str
    voice: str | None = None
    speed: float = 1.0
    language: str | None = None
    greet: bool = True
    endpoint_silence_s: float = _ENDPOINT_SILENCE_S


@dataclass(frozen=True)
class VoiceCallDeps:
    """Engine dependencies wired into one `VoiceCallSession`."""

    database: sqlite3.Connection
    speech_to_text: SpeechToText
    model: VoiceCallModel
    registry: VoiceCallRegistry
    wake_main: WakeMainAgent
    tts_downloads: LocalTtsDownloads
    clock: Clock = utc_now
    tts_stream: TtsStreamFn | None = None
    turn_runner: VoiceTurnRunner | None = None


@dataclass
class _SpeakingAttempt:
    item_id: str
    text: str = ""
    audio_bytes: int = 0
    started_at_ms: int = 0


class VoiceCallSession:
    """Manages one full-duplex voice call bound to a Teammate or Normal Chat `session_id`."""

    def __init__(
        self,
        options: VoiceCallOptions,
        deps: VoiceCallDeps,
        *,
        emit_event: EventEmit,
        emit_audio: AudioEmit,
    ) -> None:
        self._options = options
        self._deps = deps
        self._emit_event = emit_event
        self._emit_audio = emit_audio

        agent_name, description, teammate_id = resolve_call_identity(
            deps.database, options.session_id
        )
        self.call_id = options.call_id
        self.session_id = options.session_id
        self.teammate_id = teammate_id
        self.agent_name = agent_name
        self._description = description

        self._tts_config = CallTtsConfig(
            choice=_resolve_tts_choice(options.voice),
            speed=max(0.5, min(2.0, float(options.speed))),
        )
        self._language = options.language
        self._started_wall = deps.clock()
        self._started_mono = time.monotonic()  # real clock: measures in-call elapsed ms
        self._state: CallStateName = "connecting"
        self._muted = False
        self._closed = False
        self._hang_up_requested = False

        self._runner: VoiceTurnRunner = deps.turn_runner or TransportVoiceRunner(
            deps.model, options.call_id
        )
        self._history: list[Message] = []
        self._pending_inputs: list[str] = []
        self._turns: list[VoiceCallTurn] = []
        self._nudges: list[VoiceCallNudge] = []
        self._pending_work: list[str] = []

        self._stt_stream: SpeechStream | None = None
        self._audio_gate = CallAudioGate()
        self._utterance_has_audio = False
        self._utterance_has_words = False
        self._utterance_item_id: str | None = None
        self._utterance_last_partial = ""
        self._endpoint_handle: asyncio.TimerHandle | None = None
        self._last_user_turn_ms: int | None = None
        self._assistant_replied_since_user = True

        self._turn_task: asyncio.Task[None] | None = None
        self._speaking: _SpeakingAttempt | None = None

    def _elapsed_ms(self) -> int:
        elapsed = time.monotonic() - self._started_mono  # real clock: in-call elapsed timestamp
        return max(0, int(elapsed * 1000))

    def _persona(self) -> CallPersona:
        return CallPersona(
            agent_name=self.agent_name,
            description=self._description,
            user_name=rep_name(),
            spoken_language=self._language,
            teammate_id=self.teammate_id,
            timezone_name=str(rep_timezone()),
            started_at=self._started_wall,
            is_working=any(nudge.reply is None for nudge in self._nudges),
            has_landed_work=bool(self._pending_work),
        )

    async def start(self) -> None:
        """Register the call, emit `ready`, and optionally open with a spoken greeting."""
        self._deps.registry.register(self.call_id, self.session_id, self.on_work_landed)
        if isinstance(self._tts_config.choice, LocalTtsChoice):
            self._deps.tts_downloads.prefetch(self._tts_config.choice.model)
        await self._emit_event(
            {
                "type": "ready",
                "call_id": self.call_id,
                "session_id": self.session_id,
                "teammate_id": self.teammate_id,
                "agent_name": self.agent_name,
                "sample_rate_in": CALL_INPUT_SAMPLE_RATE,
                "sample_rate_out": CALL_TTS_SAMPLE_RATE,
                "tts_backend": self._tts_config.choice.backend_id,
                "voice": self._tts_config.choice.voice,
                "speed": self._tts_config.speed,
            }
        )
        await self._set_state("listening")
        if self._options.greet:
            self._schedule_turn(
                prompt="[call_connected] Open the call with one short natural spoken line.",
                store_user_turn=False,
            )

    async def update_settings(
        self,
        *,
        voice: str | None = None,
        speed: float | None = None,
        language: str | None = None,
    ) -> None:
        """Update active call voice, playback speed, or spoken language live."""
        choice = _resolve_tts_choice(voice) if voice is not None else self._tts_config.choice
        next_speed = (
            max(0.5, min(2.0, float(speed))) if speed is not None else self._tts_config.speed
        )
        self._tts_config = CallTtsConfig(choice=choice, speed=next_speed)
        if language is not None:
            self._language = language

    async def set_muted(self, *, muted: bool) -> None:
        """Mute/unmute mic; muting mid-utterance commits spoken audio so Atlas still replies."""
        if self._muted == muted:
            return
        self._muted = muted
        if muted:
            await self._set_state("muted")
            if self._utterance_has_audio:
                await self._commit_utterance()
        else:
            await self._set_state("listening")

    async def feed_audio(self, pcm: bytes) -> None:
        """Accept incoming 16 kHz mono Int16 PCM audio from the caller's microphone."""
        if self._closed or self._muted or not pcm:
            return
        if self._state == "speaking":
            self._audio_gate.reset_for_speaking()
            return
        if self._audio_gate.in_echo_guard():
            return
        if self._stt_stream is not None and self._audio_gate.should_discard_stream(
            self._stt_stream, has_words=self._utterance_has_words
        ):
            await self._discard_stt_stream()
        to_send = await self._prepare_audio_for_stt(pcm)
        stream = self._stt_stream
        if to_send and stream is not None:
            self._utterance_has_audio = True
            await stream.send(to_send)

    async def _prepare_audio_for_stt(self, pcm: bytes) -> bytes | None:
        if self._stt_stream is not None:
            return pcm
        if not self._audio_gate.can_open_stream():
            return None
        buffered = self._audio_gate.buffer_until_speech(pcm)
        if buffered is None:
            return None
        await self._open_utterance_stream()
        return buffered if self._stt_stream is not None else None

    async def _discard_stt_stream(self) -> None:
        self._cancel_endpoint_timer()
        stream = self._stt_stream
        self._stt_stream = None
        self._utterance_has_audio = False
        self._utterance_has_words = False
        self._utterance_last_partial = ""
        if stream is not None:
            with contextlib.suppress(Exception):
                await stream.close()

    async def handle_barge_in(self, heard_ms: int) -> None:
        """Cancel the current spoken reply at `heard_ms` and record what the caller heard."""
        self._audio_gate.clear_echo_guard()
        if self._turn_task is None or self._turn_task.done():
            return
        attempt = self._speaking
        self._turn_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._turn_task
        self._turn_task = None
        self._speaking = None
        if attempt is None or not attempt.text.strip():
            await self._set_state("muted" if self._muted else "listening")
            return
        total_ms = attempt.audio_bytes // CALL_PCM_BYTES_PER_MS
        heard, unheard = split_heard_remainder(attempt.text, heard_ms, total_ms)
        self._record_interrupted_turn(attempt, heard_ms, heard, unheard)
        await self._emit_event(
            {
                "type": "interrupted",
                "item_id": attempt.item_id,
                "heard_ms": heard_ms,
                "heard_text": heard,
            }
        )
        await self._set_state("muted" if self._muted else "listening")

    async def handle_user_text(self, text: str, *, as_spoken: bool = True) -> None:
        """Accept a caller text input (spoken turn or typed chat line forwarded during the call)."""
        cleaned = _clean_caller_transcript(text)
        if self._closed or not cleaned:
            return
        if not as_spoken:
            note = f"[user_message] {cleaned}"
            self._append_history("user", note)
            self._pending_inputs.append(note)
            return
        if self._state == "speaking":
            await self.handle_barge_in(0)
        await self._accept_caller_utterance(cleaned, item_id=f"u_{uuid.uuid4().hex[:8]}")

    def on_work_landed(self, reply: str) -> None:
        """Called by `VoiceCallRegistry` when the main agent answers on `voice:<call_id>`."""
        if self._closed:
            return
        now_ms = self._elapsed_ms()
        for idx in range(len(self._nudges) - 1, -1, -1):
            if self._nudges[idx].reply is None:
                self._nudges[idx] = replace(self._nudges[idx], reply=reply, landed_at_ms=now_ms)
                break
        self._pending_work.append(reply)
        if self._turn_task is None or self._turn_task.done():
            self._drain_pending_work()

    def _drain_pending_work(self) -> None:
        if self._closed or not self._pending_work:
            return
        if self._turn_task is not None and not self._turn_task.done():
            return
        landed = self._pending_work.pop(0)
        self._schedule_turn(
            prompt=f"[work_landed] {landed}",
            store_user_turn=False,
            work_landed_summary=landed,
        )

    async def wait_idle(self) -> None:
        """Await any active assistant turn (used by tests and graceful teardown)."""
        while self._turn_task is not None:
            task = self._turn_task
            with contextlib.suppress(asyncio.CancelledError):
                await task
            if self._turn_task is task:
                break

    async def close(self) -> VoiceCallRecord:
        """End the call, save `voice-calls/<call_id>.json`, and notify the main agent if needed."""
        if self._closed:
            return self._build_record()
        self._closed = True
        self._cancel_endpoint_timer()
        self._deps.registry.unregister(self.call_id)
        if self._turn_task is not None and not self._turn_task.done():
            self._turn_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._turn_task
        self._turn_task = None
        if self._stt_stream is not None:
            stream = self._stt_stream
            self._stt_stream = None
            with contextlib.suppress(Exception):
                await stream.close()
        with contextlib.suppress(Exception):
            await self._runner.close()
        record = self._build_record()
        with contextlib.suppress(OSError):
            save_call_record(record)
        notify_call_ended(
            self._deps.wake_main,
            self.session_id,
            self.call_id,
            had_nudges=bool(self._nudges),
        )
        await self._set_state("ended")
        await self._emit_event(
            {
                "type": "ended",
                "call_id": self.call_id,
                "duration_ms": record.duration_ms,
                "turns_count": len(record.turns),
            }
        )
        return record

    def _build_record(self) -> VoiceCallRecord:
        ended_wall = self._deps.clock()
        return VoiceCallRecord(
            call_id=self.call_id,
            session_id=self.session_id,
            teammate_id=self.teammate_id,
            agent_name=self.agent_name,
            started_at=self._started_wall.timestamp(),
            ended_at=ended_wall.timestamp(),
            duration_ms=self._elapsed_ms(),
            turns=tuple(self._turns),
            nudges=tuple(self._nudges),
        )

    async def _set_state(self, state: CallStateName) -> None:
        if self._state == state:
            return
        self._state = state
        await self._emit_event({"type": "state", "state": state})

    async def _open_utterance_stream(self) -> None:
        self._utterance_item_id = f"u_{uuid.uuid4().hex[:8]}"
        self._utterance_has_audio = False
        self._utterance_has_words = False
        self._utterance_last_partial = ""

        async def on_partial(text: str) -> None:
            cleaned = _clean_caller_transcript(text)
            if not cleaned or cleaned == self._utterance_last_partial:
                return
            self._utterance_last_partial = cleaned
            if spoken(cleaned):
                self._utterance_has_words = True
                if self._state == "speaking":
                    await self.handle_barge_in(0)
                self._arm_endpoint_timer()
            await self._emit_event(
                {
                    "type": "transcript",
                    "role": "user",
                    "text": cleaned,
                    "final": False,
                    "item_id": self._utterance_item_id or "",
                    "replaced": False,
                }
            )

        try:
            self._stt_stream = await self._deps.speech_to_text.open(
                on_partial,
                kind="dictation",
                take_id=f"{self.call_id}-{self._utterance_item_id}",
            )
            self._audio_gate.note_opened()
        except SpeechToTextUnavailable as error:
            self._audio_gate.note_open_failed()
            await self._emit_event(
                {"type": "error", "code": "stt_unavailable", "message": str(error)}
            )

    def _arm_endpoint_timer(self) -> None:
        self._cancel_endpoint_timer()
        loop = asyncio.get_running_loop()
        self._endpoint_handle = loop.call_later(  # real clock: silence endpointing timeout
            self._options.endpoint_silence_s,
            self._schedule_commit,
        )

    def _cancel_endpoint_timer(self) -> None:
        if self._endpoint_handle is not None:
            self._endpoint_handle.cancel()
            self._endpoint_handle = None

    def _schedule_commit(self) -> None:
        if self._closed or self._stt_stream is None:
            return
        self._schedule_turn(commit_utterance=True)

    async def _commit_utterance(self) -> None:
        self._cancel_endpoint_timer()
        stream = self._stt_stream
        item_id = self._utterance_item_id or f"u_{uuid.uuid4().hex[:8]}"
        self._stt_stream = None
        self._utterance_has_audio = False
        self._utterance_has_words = False
        self._utterance_last_partial = ""
        if stream is None:
            return
        try:
            raw = await stream.finish()
        except SpeechToTextUnavailable as error:
            await self._emit_event(
                {"type": "error", "code": "stt_unavailable", "message": str(error)}
            )
            return
        cleaned = _clean_caller_transcript(raw)
        if not spoken(cleaned):
            return
        await self._accept_caller_utterance(cleaned, item_id=item_id)

    async def _accept_caller_utterance(self, cleaned: str, *, item_id: str) -> None:
        now_ms = self._elapsed_ms()
        replaced = False
        if (
            not self._assistant_replied_since_user
            and self._turns
            and self._turns[-1].role == "user"
            and self._last_user_turn_ms is not None
            and (now_ms - self._last_user_turn_ms) <= _PAUSE_MERGE_WINDOW_MS
        ):
            prior = self._turns[-1]
            merged = f"{prior.text} {cleaned}".strip()
            self._turns[-1] = replace(prior, text=merged)
            item_id = prior.item_id
            cleaned = merged
            replaced = True
            if self._history and self._history[-1].role == "user":
                self._history[-1] = replace(self._history[-1], content=merged)
            if self._pending_inputs:
                self._pending_inputs[-1] = merged
            else:
                self._pending_inputs.append(merged)
        else:
            self._turns.append(
                VoiceCallTurn(item_id=item_id, role="user", text=cleaned, at_ms=now_ms)
            )
            self._append_history("user", cleaned)
            self._pending_inputs.append(cleaned)
        self._last_user_turn_ms = now_ms
        self._assistant_replied_since_user = False
        await self._emit_event(
            {
                "type": "transcript",
                "role": "user",
                "text": cleaned,
                "final": True,
                "item_id": item_id,
                "replaced": replaced,
            }
        )
        self._schedule_turn(prompt=None, store_user_turn=False)

    def _schedule_turn(
        self,
        *,
        prompt: str | None = None,
        store_user_turn: bool = False,
        work_landed_summary: str | None = None,
        commit_utterance: bool = False,
    ) -> None:
        if self._closed:
            return
        previous = self._turn_task

        async def _runner() -> None:
            if (
                previous is not None
                and previous is not asyncio.current_task()
                and not previous.done()
            ):
                previous.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await previous
            if commit_utterance:
                await self._commit_utterance()
                return
            if work_landed_summary is not None:
                await self._emit_event(
                    {"type": "work", "status": "landed", "summary": work_landed_summary}
                )
            if prompt is not None:
                self._append_history("user", prompt)
                self._pending_inputs.append(prompt)
            await self._run_model_turn()
            if self._hang_up_requested and not self._closed:
                await self.close()
                return
            if not self._closed:
                await self._set_state("muted" if self._muted else "listening")
                self._drain_pending_work()

        self._turn_task = asyncio.create_task(_runner())

    def _append_history(
        self,
        role: Literal["user", "assistant", "tool"],
        content: str,
        *,
        tool_calls: tuple[ToolCall, ...] = (),
        tool_call_id: str | None = None,
        tool_name: str | None = None,
    ) -> None:
        self._history.append(
            Message(
                role=role,
                content=content,
                tool_calls=tool_calls,
                tool_call_id=tool_call_id,
                tool_name=tool_name,
            )
        )

    def _record_interrupted_turn(
        self, attempt: _SpeakingAttempt, heard_ms: int, heard: str, unheard: str
    ) -> None:
        self._turns.append(
            VoiceCallTurn(
                item_id=attempt.item_id,
                role="assistant",
                text=attempt.text,
                at_ms=attempt.started_at_ms,
                interruption=TurnInterruption(
                    after_ms=heard_ms, heard_text=heard, unheard_text=unheard
                ),
            )
        )
        note = f'[Interrupted mid-reply after: "{heard}". Unheard remainder: "{unheard}"]'
        self._append_history("assistant", note)
        self._runner.note_interruption(note)

    async def _run_model_turn(self) -> None:
        await self._set_state("thinking")
        instructions = build_call_instructions(self._persona())
        tools = voice_call_tools()
        pending = tuple(self._pending_inputs)
        self._pending_inputs.clear()
        attempt = _SpeakingAttempt(
            item_id=f"a_{uuid.uuid4().hex[:8]}", started_at_ms=self._elapsed_ms()
        )
        self._speaking = attempt
        text_queue: asyncio.Queue[str | None] = asyncio.Queue()
        speaker = asyncio.create_task(self._speak_queue(attempt, text_queue))

        async def _on_text_delta(delta: str) -> None:
            if not delta:
                return
            attempt.text += delta
            await text_queue.put(delta)
            await self._emit_event(
                {
                    "type": "transcript",
                    "role": "assistant",
                    "text": attempt.text,
                    "final": False,
                    "item_id": attempt.item_id,
                    "replaced": False,
                }
            )

        try:
            await self._runner.run_turn(
                VoiceTurnInput(
                    instructions=instructions,
                    history=self._history,
                    pending_inputs=pending,
                    tools=tools,
                    execute_tool=self._run_one_tool,
                    on_text_delta=_on_text_delta,
                )
            )
            await text_queue.put(None)
            await speaker
        except asyncio.CancelledError:
            speaker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await speaker
            raise
        except Exception as error:  # noqa: BLE001 - report model failure cleanly on the socket
            speaker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await speaker
            logger.warning("voice call %s model turn failed: %s", self.call_id, error)
            await self._emit_event({"type": "error", "code": "model_error", "message": str(error)})
            return
        finally:
            if self._speaking is attempt:
                self._speaking = None

        if attempt.audio_bytes > 0:
            self._audio_gate.arm_echo_guard()
        await self._finalize_spoken_turn(attempt)

    async def _finalize_spoken_turn(self, attempt: _SpeakingAttempt) -> str:
        final_text = attempt.text.strip()
        if not final_text:
            return ""
        self._assistant_replied_since_user = True
        self._turns.append(
            VoiceCallTurn(
                item_id=attempt.item_id,
                role="assistant",
                text=final_text,
                at_ms=attempt.started_at_ms,
            )
        )
        self._append_history("assistant", final_text)
        await self._emit_event(
            {
                "type": "transcript",
                "role": "assistant",
                "text": final_text,
                "final": True,
                "item_id": attempt.item_id,
                "replaced": False,
            }
        )
        return final_text

    async def _speak_queue(
        self, attempt: _SpeakingAttempt, text_queue: asyncio.Queue[str | None]
    ) -> None:
        tts_fn = self._deps.tts_stream or self._default_tts_stream

        async def _deltas() -> AsyncIterator[str]:
            while (piece := await text_queue.get()) is not None:
                yield piece

        try:
            async for pcm in tts_fn(_deltas(), self._tts_config):
                if self._closed:
                    return
                if self._state != "speaking":
                    await self._set_state("speaking")
                attempt.audio_bytes += len(pcm)
                await self._emit_audio(pcm)
        except SpeakUnavailable as error:
            await self._emit_event(
                {"type": "error", "code": "tts_unavailable", "message": str(error)}
            )

    def _default_tts_stream(
        self, deltas: AsyncIterator[str], config: CallTtsConfig
    ) -> AsyncIterator[bytes]:
        return stream_speech_pcm(deltas, config, downloads=self._deps.tts_downloads)

    async def _tool_send_task(self, args: dict[str, Any]) -> tuple[str, bool]:
        ok, detail = relay_task_to_main_agent(
            self._deps.wake_main, self.session_id, self.call_id, str(args.get("request") or "")
        )
        if not ok:
            return json.dumps({"ok": False, "error": detail}), True
        self._nudges.append(VoiceCallNudge(request=detail, sent_at_ms=self._elapsed_ms()))
        await self._emit_event({"type": "work", "status": "started", "summary": detail[:140]})
        return (
            json.dumps({"receipt": "under way", "instructions": VOICE_RECEIPT_INSTRUCTION}),
            True,
        )

    def _tool_search(self, args: dict[str, Any]) -> tuple[str, bool]:
        raw_scope = str(args.get("scope") or "everything")
        scope: SearchScope = (
            raw_scope if raw_scope in ("this-chat", "earlier", "everything") else "everything"
        )
        hits = search_conversations(
            self._deps.database,
            self.session_id,
            ConversationSearch(
                query=str(args.get("query") or ""),
                teammate_id=self.teammate_id,
                scope=scope,
            ),
        )
        return json.dumps({"hits": hits, "if_missing": args.get("if_missing")}), True

    async def _run_one_tool(self, name: str, args: dict[str, Any]) -> tuple[str, bool]:
        if name == "send_task":
            return await self._tool_send_task(args)
        if name == "recall_text_messages":
            limit = int(args.get("limit") or 8)
            messages = recall_recent_chat(self._deps.database, self.session_id, limit=limit)
            return json.dumps({"messages": messages}), True
        if name == "search_conversations":
            return self._tool_search(args)
        if name == "stay_silent":
            return json.dumps({"ok": True}), False
        if name == "end_the_call":
            self._hang_up_requested = True
            return json.dumps({"ok": True}), False
        return json.dumps({"error": f"Unknown voice call tool {name!r}."}), True
