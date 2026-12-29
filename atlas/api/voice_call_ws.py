"""WS /voice/call: full-duplex live voice calls bound to any Teammate or Normal Chat session."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from typing import Any

from fastapi import FastAPI, WebSocket
from pydantic import TypeAdapter, ValidationError
from starlette.websockets import WebSocketDisconnect, WebSocketDisconnected, WebSocketState

from atlas.api import chat_wakes
from atlas.api.auth import accept_with_bearer
from atlas.api.contracts.voice_call import (
    VoiceCallBargeIn,
    VoiceCallClientFrame,
    VoiceCallEnd,
    VoiceCallError,
    VoiceCallErrorCode,
    VoiceCallMute,
    VoiceCallServerEvent,
    VoiceCallStart,
    VoiceCallText,
    VoiceCallUpdateSettings,
)
from atlas.api.live_sessions import LiveSessions
from atlas.harness.agent import Agent, Clock
from atlas.harness.control import CorrectionRefused
from atlas.local_tts import LocalTtsDownloads
from atlas.store import sessions as stored_sessions
from atlas.store.db import transaction
from atlas.voice.call_bridge import VoiceCallRegistry
from atlas.voice.call_model import VoiceCallModel, WaterfallVoiceRunner
from atlas.voice.call_session import (
    TtsStreamFn,
    VoiceCallDeps,
    VoiceCallOptions,
    VoiceCallSession,
)
from atlas.voice.stt import SpeechToText

logger = logging.getLogger(__name__)

_client_frames: TypeAdapter[VoiceCallClientFrame] = TypeAdapter(VoiceCallClientFrame)
_server_events: TypeAdapter[VoiceCallServerEvent] = TypeAdapter(VoiceCallServerEvent)


@dataclass(frozen=True)
class VoiceCallRuntime:
    """Collaborators wired from `create_app` into `WS /voice/call`."""

    database: sqlite3.Connection
    agent: Agent
    sessions: LiveSessions
    speech_to_text: SpeechToText
    model: VoiceCallModel
    registry: VoiceCallRegistry
    tts_downloads: LocalTtsDownloads
    clock: Clock
    tts_stream: TtsStreamFn | None = None
    use_subscription_routing: bool = True


def add_voice_call_routes(app: FastAPI, runtime: VoiceCallRuntime) -> None:
    """Mount `WS /voice/call` on `app` behind the shared bearer-token guard."""

    @app.websocket("/voice/call")
    async def voice_call(socket: WebSocket) -> None:
        await _serve(socket, runtime)


def _wake_main_agent(runtime: VoiceCallRuntime, session_id: str, wake_text: str) -> None:
    live = runtime.sessions.open(session_id)
    if live.running:
        with suppress(CorrectionRefused):
            live.correct(wake_text)
            return
    now = runtime.clock().timestamp()
    with transaction(runtime.database):
        ready = chat_wakes.own_turn(runtime.agent, runtime.database, session_id, wake_text, now=now)
    if not live.running:
        run = runtime.agent.run(
            session_id,
            ready.instruction,
            trigger="chat",
            toolset="chat",
            resume_task=ready,
            from_atlas=True,
        )
        live.start_run(ready.instruction, run)


def _session_exists(runtime: VoiceCallRuntime, session_id: str) -> bool:
    return (
        stored_sessions.find_session(runtime.database, session_id) is not None
        or runtime.sessions.get(session_id) is not None
    )


async def _send_event(socket: WebSocket, payload: dict[str, Any]) -> None:
    if WebSocketState.DISCONNECTED in (socket.client_state, socket.application_state):
        return
    if socket.client_state != WebSocketState.CONNECTED:
        return
    validated = _server_events.validate_python(payload)
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        await socket.send_text(_server_events.dump_json(validated).decode("utf-8"))


async def _send_audio(socket: WebSocket, pcm: bytes) -> None:
    if WebSocketState.DISCONNECTED in (socket.client_state, socket.application_state):
        return
    if socket.client_state != WebSocketState.CONNECTED or not pcm:
        return
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        await socket.send_bytes(pcm)


async def _send_error(socket: WebSocket, code: VoiceCallErrorCode, message: str) -> None:
    await _send_event(
        socket,
        VoiceCallError(code=code, message=message).model_dump(mode="json"),
    )


async def _receive_start(socket: WebSocket) -> VoiceCallStart | None:
    raw = await socket.receive()
    if raw.get("type") == "websocket.disconnect":
        return None
    text = raw.get("text")
    if not isinstance(text, str):
        await _send_error(socket, "bad_request", "First frame must be a JSON start frame.")
        return None
    try:
        frame = _client_frames.validate_json(text)
    except ValidationError:
        await _send_error(socket, "bad_request", "Invalid start frame.")
        return None
    if not isinstance(frame, VoiceCallStart):
        await _send_error(socket, "bad_request", "First frame must have type 'start'.")
        return None
    return frame


async def _handle_control(session: VoiceCallSession, frame: VoiceCallClientFrame) -> bool:
    """Apply one client control frame; returns True when the call should end."""
    match frame:
        case VoiceCallMute(muted=muted):
            await session.set_muted(muted=muted)
        case VoiceCallBargeIn(heard_ms=heard_ms):
            await session.handle_barge_in(heard_ms)
        case VoiceCallText(text=text, as_spoken=as_spoken):
            await session.handle_user_text(text, as_spoken=as_spoken)
        case VoiceCallUpdateSettings(voice=voice, speed=speed, language=language):
            await session.update_settings(voice=voice, speed=speed, language=language)
        case VoiceCallEnd():
            return True
        case VoiceCallStart():
            pass
    return False


async def _serve(socket: WebSocket, runtime: VoiceCallRuntime) -> None:
    await accept_with_bearer(socket)
    session: VoiceCallSession | None = None
    try:
        start = await _receive_start(socket)
        if start is None:
            return
        if not _session_exists(runtime, start.session_id):
            await _send_error(socket, "session_not_found", f"No session {start.session_id!r}.")
            return
        turn_runner = (
            WaterfallVoiceRunner(
                runtime.database,
                start.session_id,
                start.call_id,
                runtime.model,
                clock=runtime.clock,
            )
            if runtime.use_subscription_routing
            else None
        )
        deps = VoiceCallDeps(
            database=runtime.database,
            speech_to_text=runtime.speech_to_text,
            model=runtime.model,
            registry=runtime.registry,
            wake_main=lambda sid, text: _wake_main_agent(runtime, sid, text),
            tts_downloads=runtime.tts_downloads,
            clock=runtime.clock,
            tts_stream=runtime.tts_stream,
            turn_runner=turn_runner,
        )
        options = VoiceCallOptions(
            call_id=start.call_id,
            session_id=start.session_id,
            voice=start.voice,
            speed=start.speed if start.speed is not None else 1.0,
            language=start.language,
            greet=start.greet,
        )
        session = VoiceCallSession(
            options,
            deps,
            emit_event=lambda payload: _send_event(socket, payload),
            emit_audio=lambda pcm: _send_audio(socket, pcm),
        )
        try:
            await session.start()
        except RuntimeError as error:
            session = None
            await _send_error(socket, "call_already_active", str(error))
            return
        await _pump_client(socket, session)
    except (WebSocketDisconnect, WebSocketDisconnected):
        pass
    finally:
        if session is not None:
            await session.close()
        if WebSocketState.DISCONNECTED not in (socket.client_state, socket.application_state):
            with suppress(Exception):
                await socket.close()


async def _pump_client(socket: WebSocket, session: VoiceCallSession) -> None:
    while True:
        raw = await socket.receive()
        if raw.get("type") == "websocket.disconnect":
            return
        audio = raw.get("bytes")
        if isinstance(audio, (bytes, bytearray)):
            await session.feed_audio(bytes(audio))
            continue
        text = raw.get("text")
        if not isinstance(text, str):
            continue
        try:
            frame = _client_frames.validate_json(text)
        except ValidationError:
            await _send_error(socket, "bad_request", "Unreadable control frame.")
            continue
        if await _handle_control(session, frame):
            return
