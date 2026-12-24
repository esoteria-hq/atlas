"""WS /voice/dictate and /voice/compose: binary audio in, transcript events out, one take per
socket."""

import asyncio
import time
from collections.abc import Awaitable, Callable, Coroutine, MutableMapping
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from fastapi import FastAPI, WebSocket
from pydantic import TypeAdapter, ValidationError
from starlette.websockets import WebSocketDisconnect, WebSocketDisconnected, WebSocketState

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
    VoiceStatus,
)
from atlas.harness.agent import Clock
from atlas.listened import Listening
from atlas.store import db, takes
from atlas.voice import dictate
from atlas.voice.stt import (
    SpeechKeyRefused,
    SpeechStream,
    SpeechToText,
    SpeechToTextBroken,
    SpeechToTextDownloadFailed,
    SpeechToTextPreparing,
    SpeechToTextUnavailable,
    SpeechToTextUnsupported,
)

_frames: TypeAdapter[DictateFrame] = TypeAdapter(DictateFrame)
_SOCKET_GONE = (WebSocketDisconnect, WebSocketDisconnected, OSError)
PCM16_BYTES_PER_MS = 32  # 16 kHz mono, two bytes a sample
OUTCOME_WAIT_S = 10
# Emit `status: warming` only when opening the speech backend takes longer than this threshold so
# already-warm takes send zero extra frames on the wire.
WARMING_AFTER_S = 0.25


class _BadFrame(Exception):
    pass


class _Gone(Exception): ...


@dataclass(frozen=True)
class _Heard:
    start: DictateStart
    started_at: datetime
    text: str
    audio_bytes: int
    # How long the text took after `stop`.
    finish_ms: int


type _Listener = Callable[[WebSocket, SpeechToText, Clock], Awaitable[object]]


def add_voice_routes(app: FastAPI, speech_to_text: SpeechToText, clock: Clock) -> None:
    @app.websocket("/voice/dictate")
    async def dictate_take(socket: WebSocket) -> None:
        await _serve(socket, speech_to_text, clock, _take)

    @app.websocket("/voice/compose")
    async def compose_press(socket: WebSocket) -> None:
        await _serve(socket, speech_to_text, clock, _press)


async def _serve(
    socket: WebSocket, speech_to_text: SpeechToText, clock: Clock, listen: _Listener
) -> None:
    await accept_with_bearer(socket)
    try:
        await listen(socket, speech_to_text, clock)
    except _BadFrame:
        await _fail(socket, "bad_request")
    except (_Gone, *_SOCKET_GONE):
        pass  # the desktop left; a send to it found out first
    await _close(socket)


async def _press(socket: WebSocket, speech_to_text: SpeechToText, clock: Clock) -> _Heard | None:
    return await _heard(socket, speech_to_text, clock, "compose")


async def _take(socket: WebSocket, speech_to_text: SpeechToText, clock: Clock) -> None:
    heard = await _heard(socket, speech_to_text, clock, "dictation")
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


async def _heard(
    socket: WebSocket, speech_to_text: SpeechToText, clock: Clock, kind: Listening
) -> _Heard | None:
    start = await _receive_frame(socket)
    if not isinstance(start, DictateStart):
        raise _BadFrame
    started_at = clock()

    async def relay_partial(text: str) -> None:
        with suppress(*_SOCKET_GONE):  # the desktop left: the take ends on its own
            await socket.send_text(TranscriptPartial(text=text).model_dump_json(exclude_none=True))

    async def relay_checked(heard_ms: int, voice_checked: bool) -> None:
        partial = TranscriptPartial(text="", heard_ms=heard_ms, voice_checked=voice_checked or None)
        with suppress(*_SOCKET_GONE):
            await socket.send_text(partial.model_dump_json(exclude_none=True))

    try:
        stream, pending, in_flight_recv = await _open_unless_cancelled(
            socket,
            speech_to_text.open(
                relay_partial, on_checked=relay_checked, kind=kind, take_id=start.take_id
            ),
        )
    except SpeechKeyRefused:
        await _fail(socket, "stt_key_refused")
        return None
    except SpeechToTextPreparing:
        await _fail(socket, "stt_preparing")
        return None
    except SpeechToTextBroken:
        await _fail(socket, "stt_download_broken")
        return None
    except SpeechToTextDownloadFailed:
        await _fail(socket, "stt_download_failed")
        return None
    except SpeechToTextUnsupported:
        await _fail(socket, "stt_unsupported")
        return None
    except SpeechToTextUnavailable:
        await _fail(socket, "stt_unavailable")
        return None
    try:
        audio_bytes = 0
        for chunk in pending.chunks:
            audio_bytes += len(chunk)
            await stream.send(chunk)
        if not pending.stopped:
            audio_bytes += await _stream_until_stop(socket, stream, first_receive=in_flight_recv)
            in_flight_recv = None
    except BaseException:
        await _cancel_task(in_flight_recv)
        await stream.close()
        raise
    stopped = time.monotonic()  # real clock: measures how long the finish took
    try:
        text = dictate.text_to_type(
            await _finished_unless_cancelled(socket, stream, first_receive=in_flight_recv)
        )
    except SpeechKeyRefused:
        await _fail(socket, "stt_key_refused")
        return None
    except SpeechToTextUnavailable:
        await _fail(socket, "stt_unavailable")
        return None
    # real clock: measures how long the finish took
    finish_ms = round((time.monotonic() - stopped) * 1000)
    await socket.send_text(TranscriptFinal(take_id=start.take_id, text=text).model_dump_json())
    return _Heard(start, started_at, text, audio_bytes, finish_ms)


async def _cancel_task(task: asyncio.Task[Any] | None) -> None:
    if task is None:
        return
    if not task.done():
        task.cancel()
        await asyncio.wait([task])
    if not task.cancelled():
        task.exception()


async def _stream_until_stop(
    socket: WebSocket,
    stream: SpeechStream,
    *,
    first_receive: asyncio.Task[MutableMapping[str, Any]] | None = None,
) -> int:
    audio_bytes = 0
    pending_recv = first_receive
    try:
        while True:
            if pending_recv is not None:
                message = await pending_recv
                pending_recv = None
            else:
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
    finally:
        await _cancel_task(pending_recv)


@dataclass
class _PendingAudio:
    chunks: list[bytes] = field(default_factory=list[bytes])
    stopped: bool = False


async def _race[T, U](
    work: Coroutine[Any, Any, T] | asyncio.Task[T],
    watching: Coroutine[Any, Any, U] | asyncio.Task[U],
    *,
    wait_for: float | None = None,
) -> tuple[asyncio.Task[T], asyncio.Task[U]]:
    primary = asyncio.ensure_future(work)
    secondary = asyncio.ensure_future(watching)
    await asyncio.wait([primary, secondary], timeout=wait_for, return_when=asyncio.FIRST_COMPLETED)
    return primary, secondary


def _consume_pending(message: MutableMapping[str, Any], pending: _PendingAudio) -> None:
    if message["type"] == "websocket.disconnect":
        raise _Gone
    if pending.stopped:
        with suppress(_BadFrame):
            if isinstance(_parse(message.get("text")), DictateCancel):
                raise _Gone
        return
    if message.get("bytes") is not None:
        pending.chunks.append(message["bytes"])
        return
    frame = _parse(message.get("text"))
    if isinstance(frame, DictateStop):
        pending.stopped = True
        return
    if isinstance(frame, DictateCancel):
        raise _Gone
    raise _BadFrame


async def _send_status(socket: WebSocket, status: str) -> None:
    frame = VoiceStatus(status="warming" if status == "warming" else "listening").model_dump_json()
    with suppress(*_SOCKET_GONE):
        await socket.send_text(frame)


async def _cancel_opening(opening_task: asyncio.Task[SpeechStream]) -> None:
    opening_task.cancel()
    await asyncio.wait([opening_task])
    if not opening_task.cancelled() and opening_task.exception() is None:
        await opening_task.result().close()


async def _open_unless_cancelled(
    socket: WebSocket, opening_coro: Coroutine[Any, Any, SpeechStream]
) -> tuple[SpeechStream, _PendingAudio, asyncio.Task[MutableMapping[str, Any]] | None]:
    """Open the speech stream while buffering audio and cancelling immediately on Esc/disconnect.
    Emits `status: warming` if opening exceeds `WARMING_AFTER_S`, then `status: listening`."""
    pending = _PendingAudio()
    opening: Coroutine[Any, Any, SpeechStream] | asyncio.Task[SpeechStream] = opening_coro
    receiving: (
        Coroutine[Any, Any, MutableMapping[str, Any]] | asyncio.Task[MutableMapping[str, Any]]
    ) = socket.receive()
    started = time.monotonic()  # real clock: measures startup warming threshold
    warned = False
    while True:
        elapsed = time.monotonic() - started  # real clock: measures startup warming threshold
        wait_for = None if warned else max(0.0, WARMING_AFTER_S - elapsed)
        opening_task, recv_task = await _race(opening, receiving, wait_for=wait_for)
        opening, receiving = opening_task, recv_task
        if not opening_task.done() and not recv_task.done():
            warned = True
            if not pending.stopped:
                await _send_status(socket, "warming")
            continue
        if recv_task.done():
            try:
                _consume_pending(recv_task.result(), pending)
            except BaseException:
                await _cancel_opening(opening_task)
                raise
            if opening_task.done():
                stream = opening_task.result()
                if warned and not pending.stopped:
                    await _send_status(socket, "listening")
                return stream, pending, None
            receiving = socket.receive()
            continue
        try:
            stream = opening_task.result()
        except BaseException:
            await _cancel_task(recv_task)
            raise
        if warned and not pending.stopped:
            await _send_status(socket, "listening")
        return stream, pending, recv_task


async def _finished_unless_cancelled(
    socket: WebSocket,
    stream: SpeechStream,
    *,
    first_receive: asyncio.Task[MutableMapping[str, Any]] | None = None,
) -> str:
    """The take's text; a `cancel` (Esc) or the desktop leaving while it is heard drops it."""
    finishing, leaving = await _race(stream.finish(), _until_cancelled(socket, first_receive))
    if leaving.done():
        finishing.cancel()
        await asyncio.wait([finishing])
        if not finishing.cancelled():
            finishing.exception()
        raise _Gone
    leaving.cancel()
    await asyncio.wait([leaving])
    return finishing.result()


async def _until_cancelled(
    socket: WebSocket, first_receive: asyncio.Task[MutableMapping[str, Any]] | None = None
) -> None:
    pending_recv = first_receive
    try:
        while True:
            try:
                if pending_recv is not None:
                    message = await pending_recv
                    pending_recv = None
                else:
                    message = await socket.receive()
            except _SOCKET_GONE:
                return
            if message["type"] == "websocket.disconnect":
                return
            with suppress(_BadFrame):
                if isinstance(_parse(message.get("text")), DictateCancel):
                    return
    finally:
        await _cancel_task(pending_recv)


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
    try:
        async with asyncio.timeout(OUTCOME_WAIT_S):
            while True:
                message = await socket.receive()
                if message["type"] == "websocket.disconnect":
                    return None
                if message.get("text") is None:
                    continue
                frame = _parse(message["text"])
                return frame.outcome if isinstance(frame, DictateOutcome) else None
    except (TimeoutError, _BadFrame, *_SOCKET_GONE):
        return None


def _save(take: takes.Take) -> None:
    connection = db.connect()
    try:
        takes.save(connection, take)
    finally:
        connection.close()


async def _fail(socket: WebSocket, code: VoiceErrorCode) -> None:
    with suppress(*_SOCKET_GONE):
        await socket.send_text(VoiceError(code=code).model_dump_json())
    await _close(socket)


async def _close(socket: WebSocket) -> None:
    """Closes `socket`; a desktop that already left, which the socket may not know yet, is fine."""
    if WebSocketState.DISCONNECTED not in (socket.client_state, socket.application_state):
        with suppress(*_SOCKET_GONE):
            await socket.close()
