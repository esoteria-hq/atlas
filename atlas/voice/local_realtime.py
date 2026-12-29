"""Live incremental streaming against `nemo-speech serve`'s native WebSocket endpoint
(`/v1/audio/transcriptions/realtime`) for cache-aware streaming models such as Nemotron 3.5."""

import asyncio
import contextlib
import json
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, cast

from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import ConnectionClosed, WebSocketException
from websockets.frames import CloseCode

from atlas.listened import Listened, Listening, log_listened
from atlas.voice import voice_detector
from atlas.voice.stt import (
    FINISH_WITHIN,
    OnChecked,
    OnPartial,
    SpeechToTextUnavailable,
    spoken,
)

PCM16_BYTES_A_SECOND = 32_000
_OPEN_TIMEOUT_S = 5.0
_OFFLOAD_VAD_BYTES = PCM16_BYTES_A_SECOND // 2

log = logging.getLogger(__name__)


class StreamingUnsupported(Exception):
    """The running local speech server rejected realtime streaming for the loaded model."""


@dataclass(frozen=True)
class RealtimeConfig:
    """Session configuration for one local realtime transcription take."""

    by: str
    on_partial: OnPartial | None = None
    voices: voice_detector.Voices | None = None
    on_checked: OnChecked | None = None
    kind: Listening = "dictation"
    take_id: str | None = None
    language: str | None = None
    keyterms: Sequence[str] = ()
    finish_timeout: float = FINISH_WITHIN


async def open_realtime(url: str, config: RealtimeConfig) -> "LocalRealtimeStream":
    """Open one realtime transcription stream on `url`. Raises `StreamingUnsupported` when the
    server rejects streaming for the loaded model (for example an offline-only model)."""
    connection = await connect(
        url,
        open_timeout=_OPEN_TIMEOUT_S,
        close_timeout=0.5,
        compression=None,
    )
    try:
        first_raw = await asyncio.wait_for(connection.recv(), timeout=_OPEN_TIMEOUT_S)
        first = _parse_json(first_raw)
        if first.get("type") == "error":
            code = _error_code(first)
            if code == "streaming_unsupported":
                raise StreamingUnsupported(str(first))
            raise SpeechToTextUnavailable(f"{config.by} realtime error: {code or 'unknown'}")
        session: dict[str, Any] = {
            "sample_rate": 16_000,
            "automatic_punctuation": True,
        }
        if config.language:
            session["language"] = config.language
        cleaned_terms = [term.strip() for term in config.keyterms if term.strip()]
        if cleaned_terms:
            session["speech_contexts"] = [{"phrases": cleaned_terms, "boost": 3.0}]
        await connection.send(json.dumps({"type": "session.update", "session": session}))
    except BaseException:
        with contextlib.suppress(Exception):
            await connection.close()
        raise

    return LocalRealtimeStream(connection, config)


def _parse_json(raw: str | bytes) -> dict[str, Any]:
    text = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else raw
    parsed: Any = json.loads(text)
    return cast(dict[str, Any], parsed) if isinstance(parsed, dict) else {}


def _error_code(frame: dict[str, Any]) -> str:
    nested: Any = frame.get("error")
    if isinstance(nested, dict):
        nested_code = cast(dict[str, Any], nested).get("code")
        if isinstance(nested_code, str):
            return nested_code
    code: Any = frame.get("code")
    return code if isinstance(code, str) else ""


class LocalRealtimeStream:
    """One live local take streamed directly to `nemo-speech serve`'s realtime WebSocket."""

    def __init__(self, connection: ClientConnection, config: RealtimeConfig) -> None:
        self._connection = connection
        self._on_partial = config.on_partial
        self._by = config.by
        self._finish_timeout = config.finish_timeout
        self._voices = config.voices if config.voices is not None else voice_detector.Voices(None)
        self._on_checked = config.on_checked
        self._kind: Listening = config.kind
        self._take_id = config.take_id
        self._began = time.monotonic()  # real clock: measures how long a take lasted
        self._audio_bytes = 0
        self._attempted_audio_bytes = 0
        self._finishing = False
        self._committed = False
        self._problem: str | None = None
        self._logged = False
        self._finals: list[str] = []
        self._interim = ""
        self._last_partial: str | None = None
        self._heard_words = False
        self._said_heard = -1
        self._reader = asyncio.create_task(self._read())

    @property
    def is_closed(self) -> bool:
        return self._reader.done()

    async def send(self, audio: bytes) -> None:
        if not audio:
            return
        self._attempted_audio_bytes += len(audio)
        if self._voices.checked and len(audio) >= _OFFLOAD_VAD_BYTES:
            await asyncio.to_thread(self._voices.hear, audio)
        else:
            self._voices.hear(audio)
        with contextlib.suppress(ConnectionClosed):
            await self._connection.send(audio)
            self._audio_bytes += len(audio)
        await self._say_heard()

    async def finish(self) -> str:
        self._finishing = True
        finished = time.monotonic()  # real clock: measures how long the finish took
        try:
            if self._audio_bytes > 0:
                with contextlib.suppress(ConnectionClosed):
                    await self._connection.send('{"type": "input_audio_buffer.commit"}')
                try:
                    await asyncio.wait_for(asyncio.shield(self._reader), self._finish_timeout)
                except TimeoutError:
                    self._problem = (
                        f"stalled: no commit within {self._finish_timeout:g} s of finishing"
                    )
        finally:
            elapsed = time.monotonic() - finished  # real clock: measures how long the finish took
            await self.close(finished_elapsed=elapsed)
        text = self._text()
        failed = self._problem is not None or (
            self._audio_bytes > 0
            and not self._committed
            and self._connection.close_code not in (None, CloseCode.NORMAL_CLOSURE)
        )
        if failed and self._attempted_audio_bytes > 0 and not text:
            raise SpeechToTextUnavailable(self._problem or f"closed {self._connection.close_code}")
        return text

    async def close(self, *, finished_elapsed: float | None = None) -> None:
        dropped = not self._reader.done() and not self._finishing
        self._reader.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self._reader
        with contextlib.suppress(Exception):
            await self._connection.close()
        self._ended(dropped=dropped, finished_elapsed=finished_elapsed)

    def _text(self) -> str:
        interim = self._interim.strip()
        parts = [*self._finals, interim] if interim else self._finals
        return " ".join(parts)

    async def _say_heard(self) -> None:
        if self._heard_words or self._finishing or not self._on_checked:
            return
        heard = self._voices.quiet_to(self._audio_bytes) * 1000 // PCM16_BYTES_A_SECOND
        if heard > self._said_heard:
            self._said_heard = heard
            await self._on_checked(heard, self._voices.checked)

    async def _emit_partial(self) -> None:
        text = self._text()
        if spoken(text):
            self._heard_words = True
        if self._on_partial and not self._finishing and text != self._last_partial:
            self._last_partial = text
            await self._on_partial(text)

    async def _handle_frame(self, frame: dict[str, Any]) -> bool:
        """Process one realtime event frame; returns True when reading should stop."""
        frame_type = frame.get("type")
        if frame_type == "conversation.item.input_audio_transcription.delta":
            delta = frame.get("delta")
            if isinstance(delta, str) and delta:
                self._interim += delta
                await self._emit_partial()
            return False
        if frame_type == "conversation.item.input_audio_transcription.completed":
            transcript = frame.get("transcript")
            cleaned = transcript.strip() if isinstance(transcript, str) else ""
            if cleaned:
                self._finals.append(cleaned)
            self._interim = ""
            await self._emit_partial()
            return False
        if frame_type == "input_audio_buffer.committed":
            self._committed = True
            return self._finishing
        if frame_type == "error":
            code = _error_code(frame)
            self._problem = f"error {code or 'unknown'}"
            return True
        return False

    async def _read(self) -> None:
        try:
            await self._say_heard()
            async for raw in self._connection:
                if await self._handle_frame(_parse_json(raw)):
                    return
        except ConnectionClosed:
            pass
        except WebSocketException as error:
            self._problem = f"error {type(error).__name__}"
        except Exception as error:  # noqa: BLE001 - keep what was heard; log why the stream stopped
            self._problem = f"error {type(error).__name__}"
        finally:
            if not self._committed and not self._finishing:
                self._ended()

    def _ended(self, *, dropped: bool = False, finished_elapsed: float | None = None) -> None:
        if self._logged:
            return
        self._logged = True
        if dropped:
            closed = "dropped by Atlas before it finished (realtime)"
        elif finished_elapsed is not None:
            closed = f"finished in {finished_elapsed:.1f} s (realtime)"
        elif self._committed:
            closed = "committed (realtime)"
        else:
            closed = f"{self._connection.close_code} (realtime)"
        if self._problem:
            closed = f"{closed}, {self._problem}"
        log_listened(
            Listened(
                self._by,
                self._kind,
                self._take_id,
                self._audio_bytes / PCM16_BYTES_A_SECOND,
                self._audio_bytes,
                time.monotonic() - self._began,  # real clock: measures how long a take lasted
                closed,
                self._problem is not None,
                len(self._text().split()),
                sent=False,
            )
        )
