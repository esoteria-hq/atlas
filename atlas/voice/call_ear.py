"""Continuous-call audio gate: suppresses speaker-bleed echo while Atlas talks, buffers pre-roll
audio until Silero VAD detects speech, backs off after STT open errors, and rotates stale silent
STT streams before offline batch streams stall."""

from __future__ import annotations

import time
from typing import Protocol

from atlas.voice import local_stt

CALL_INPUT_SAMPLE_RATE = 16_000
_PRE_ROLL_BYTES = CALL_INPUT_SAMPLE_RATE * 2 * 4 // 10  # 400 ms of 16 kHz mono Int16 PCM
_VAD_START_THRESHOLD = 0.4
_VAD_START_WINDOWS = 2
_STT_RETRY_BACKOFF_S = 2.0
_STT_IDLE_ROTATE_S = 12.0
_POST_SPEECH_ECHO_GUARD_S = 0.15


class _Detector(Protocol):
    def hear(self, pcm: bytes) -> list[float]: ...


class CallAudioGate:
    """Owns echo suppression, VAD speech onset with pre-roll, and STT lifecycle timing."""

    def __init__(self, detector: _Detector | None = None) -> None:
        self._detector: _Detector | None = (
            detector if detector is not None else local_stt.installed_voice_detector()
        )
        self._pre_roll = bytearray()
        self._vad_speech_windows = 0
        self._stt_opened_mono = 0.0
        self._stt_retry_after_mono = 0.0
        self._echo_guard_until_mono = 0.0

    def reset_for_speaking(self) -> None:
        self._pre_roll.clear()
        self._vad_speech_windows = 0

    def clear_echo_guard(self) -> None:
        self._echo_guard_until_mono = 0.0

    def arm_echo_guard(self) -> None:
        self._echo_guard_until_mono = (
            time.monotonic() + _POST_SPEECH_ECHO_GUARD_S  # real clock: speaker tail guard
        )

    def in_echo_guard(self) -> bool:
        return time.monotonic() < self._echo_guard_until_mono  # real clock: echo guard check

    def should_discard_stream(self, stream: object, *, has_words: bool) -> bool:
        if bool(getattr(stream, "is_closed", False)):
            return True
        now = time.monotonic()  # real clock: idle silent stream rotation
        return not has_words and (now - self._stt_opened_mono) >= _STT_IDLE_ROTATE_S

    def can_open_stream(self) -> bool:
        return time.monotonic() >= self._stt_retry_after_mono  # real clock: retry backoff check

    def note_opened(self) -> None:
        self._stt_opened_mono = time.monotonic()  # real clock: tracks idle stream age
        self._stt_retry_after_mono = 0.0

    def note_open_failed(self) -> None:
        self._stt_retry_after_mono = (
            time.monotonic() + _STT_RETRY_BACKOFF_S  # real clock: retry backoff
        )

    def buffer_until_speech(self, pcm: bytes) -> bytes | None:
        """Buffer incoming audio while idle; returns audio to send once speech begins (or passes
        `pcm` straight through when no local VAD detector is installed)."""
        if self._detector is None:
            return pcm
        self._pre_roll.extend(pcm)
        if len(self._pre_roll) > _PRE_ROLL_BYTES:
            del self._pre_roll[:-_PRE_ROLL_BYTES]
        for prob in self._detector.hear(pcm):
            if prob >= _VAD_START_THRESHOLD:
                self._vad_speech_windows += 1
                if self._vad_speech_windows >= _VAD_START_WINDOWS:
                    self._vad_speech_windows = 0
                    buffered = bytes(self._pre_roll)
                    self._pre_roll.clear()
                    return buffered
            else:
                self._vad_speech_windows = 0
        return None
