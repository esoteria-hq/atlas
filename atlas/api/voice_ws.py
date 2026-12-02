"""WS /voice/dictate and /voice/compose: binary audio in, transcript events out, one take per
socket. A Dictate take reports where its text went and is saved; a Compose press is neither."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import FastAPI, WebSocket
from pydantic import TypeAdapter, ValidationError
from starlette.websockets import WebSocketState

from atlas.api.auth import accept_with_bearer
from atlas.api.contracts.voice import (
    DictateCancel,
    DictateFrame,
    DictateOutcome,
    DictateStart,
    DictateStop,
    TakeOutcome,
    TranscriptFinal,
    TranscriptPartial,
    VoiceError,
    VoiceErrorCode,
)
from atlas.integrations.deepgram import Listening
from atlas.store import db, takes
from atlas.voice import dictate
from atlas.voice.stt import SpeechStream, SpeechToText, SpeechToTextUnavailable

_frames: TypeAdapter[DictateFrame] = TypeAdapter(DictateFrame)
PCM16_BYTES_PER_MS = 32  # 16 kHz mono, two bytes a sample
OUTCOME_WAIT_S = 10  # typing waits on the helper (5 s at most) and the clipboard


class _BadFrame(Exception):
    pass


class _Gone(Exception):
    """The desktop hung up or cancelled: the take is dropped."""


@dataclass(frozen=True)
class _Heard:
    """One listening press, its TranscriptFinal sent."""

    start: DictateStart
    started_at: datetime
    text: str
    audio_bytes: int
    # How long the text took after `stop`.
    finish_ms: int


type _Listener = Callable[[WebSocket, SpeechToText], Awaitable[object]]


def add_voice_routes(app: FastAPI, speech_to_text: SpeechToText) -> None:
    @app.websocket("/voice/dictate")
    async def dictate_take(socket: WebSocket) -> None:
        await _serve(socket, speech_to_text, _take)

    @app.websocket("/voice/compose")
    async def compose_press(socket: WebSocket) -> None:
        await _serve(socket, speech_to_text, _press)


async def _serve(socket: WebSocket, speech_to_text: SpeechToText, listen: _Listener) -> None:
    await accept_with_bearer(socket)
    try:
        await listen(socket, speech_to_text)
    except _BadFrame:
        await _fail(socket, "bad_request")
    except _Gone:
        pass
    await _close(socket)


async def _press(socket: WebSocket, speech_to_text: SpeechToText) -> _Heard | None:
    return await _heard(socket, speech_to_text, "compose")


async def _take(socket: WebSocket, speech_to_text: SpeechToText) -> None:
    heard = await _heard(socket, speech_to_text, "dictation")
    if heard is None:
        return
    outcome = await _reported_outcome(socket)
    _save(
        takes.Take(
            id=heard.start.take_id,
            started_at=heard.started_at,
            app=heard.start.app,
            text=heard.text,
            outcome=outcome,
            audio_ms=heard.audio_bytes // PCM16_BYTES_PER_MS,
            finish_ms=heard.finish_ms,
        )
    )


async def _heard(socket: WebSocket, speech_to_text: SpeechToText, kind: Listening) -> _Heard | None:
    """Listen from `start` to `stop` and answer TranscriptFinal. None when speech to text is down
    (the desktop was told)."""
    start = await _receive_frame(socket)
    if not isinstance(start, DictateStart):
        raise _BadFrame
    started_at = datetime.now(UTC)  # noqa: TID251 - written before the clock rule

    async def relay_partial(text: str) -> None:
        await socket.send_text(TranscriptPartial(text=text).model_dump_json())

    try:
        stream = await speech_to_text.open(relay_partial, kind=kind, take_id=start.take_id)
    except SpeechToTextUnavailable:
        await _fail(socket, "stt_unavailable")
        return None
    try:
        audio_bytes = await _stream_until_stop(socket, stream)
    except BaseException:
        # Hung up, cancelled, a bad frame, or the engine stopping: the stream goes now, so the
        # take's line is written and its socket to the service isn't left open.
        await stream.close()
        raise
    stopped = time.monotonic()  # real clock: measures how long the finish took
    text = dictate.text_to_type(await stream.finish())
    # real clock: measures how long the finish took
    finish_ms = round((time.monotonic() - stopped) * 1000)
    await socket.send_text(TranscriptFinal(take_id=start.take_id, text=text).model_dump_json())
    return _Heard(start, started_at, text, audio_bytes, finish_ms)


async def _stream_until_stop(socket: WebSocket, stream: SpeechStream) -> int:
    """Forward audio until `stop`; returns the bytes forwarded."""
    audio_bytes = 0
    while True:
        message = await socket.receive()
        if message["type"] == "websocket.disconnect":
            raise _Gone
        if message.get("bytes") is not None:
            audio_bytes += len(message["bytes"])
            await stream.send(message["bytes"])
            continue
        frame = _parse(message.get("text"))
        if isinstance(frame, DictateStop):
            return audio_bytes
        if isinstance(frame, DictateCancel):
            raise _Gone
        raise _BadFrame


async def _receive_frame(socket: WebSocket) -> DictateFrame:
    message = await socket.receive()
    if message["type"] == "websocket.disconnect":
        raise _Gone
    return _parse(message.get("text"))


def _parse(text: str | None) -> DictateFrame:
    if text is None:
        raise _BadFrame
    try:
        return _frames.validate_json(text)
    except ValidationError as error:
        raise _BadFrame from error


async def _reported_outcome(socket: WebSocket) -> TakeOutcome | None:
    """The desktop's outcome frame, or None if it hangs up or stays quiet too long."""
    try:
        async with asyncio.timeout(OUTCOME_WAIT_S):
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    return None
                # Mic audio can straggle in after `stop`; it no longer matters.
                if message.get("text") is None:
                    continue
                frame = _parse(message["text"])
                return frame.outcome if isinstance(frame, DictateOutcome) else None
    except (TimeoutError, _BadFrame):
        return None


def _save(take: takes.Take) -> None:
    connection = db.connect()
    try:
        takes.save(connection, take)
    finally:
        connection.close()


async def _fail(socket: WebSocket, code: VoiceErrorCode) -> None:
    await socket.send_text(VoiceError(code=code).model_dump_json())
    await _close(socket)


async def _close(socket: WebSocket) -> None:
    if WebSocketState.DISCONNECTED not in (socket.client_state, socket.application_state):
        await socket.close()
