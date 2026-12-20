"""Where a Dictate or Compose take holds a voice, found as it comes by Silero VAD (MIT,
`speech_models.VOICE_DETECTOR`) run with ONNX Runtime: only that reaches the local model, and a
tapped press waits only for a voice it hasn't made out yet. Loud clicks, the start tone and a room's
noise are no voice: in the container the model made words of them ("Yeah.", "The")."""

import importlib
from functools import cache
from pathlib import Path
from typing import Any, Protocol

import numpy as np

WINDOW = 1024
"""Bytes the detector judges at a time: 512 samples of 16 kHz PCM16, 32 ms."""
_CONTEXT = 64
_RATE = np.array(16_000, dtype=np.int64)

# A window starts a voice at this likelihood and ends it under the second, as Silero's own
# hysteresis does. Measured on the container's 85 recorded presses: every word (34, a soft "Okay"
# over the whole start tone among them, at 0.47) went over 0.4, while the tone peaked at 0.31, loud
# clicks at 0.5 for one window and a room's noise at 0.07.
_STARTS = 0.4
_ENDS = 0.25
# A voice lasts at least two windows: a click or the tone's echo goes over for one.
_SHORTEST = 2
_SECOND = 32_000
PAD = _SECOND * 3 // 10
"""What the model hears around a voice: the detector's likelihood rises up to 0.2 s after a soft
word's start, and a word's edges (a soft /s/) are quieter than its middle."""
QUIET_AFTER = _SECOND
"""A voice is over after a second with none: "um", a pause and a sentence are one voice."""
HOLD = _SECOND * 7 // 10
"""How far behind the detector the take is said to be heard with no voice: its likelihood rises up
to 0.2 s late, and a sentence begun 4.3 s after the start tone kept its tapped press open in PR
#255's container runs, so it still does."""


class Model(Protocol):
    """Silero's ONNX model as ONNX Runtime runs it."""

    def run(self, outputs: None, feed: dict[str, np.ndarray], /) -> list[np.ndarray]: ...


@cache
def session_at(path: Path) -> Model:
    """The model in `path`, loaded once per engine (ONNX Runtime only by an engine that hears
    takes here; it ships no types)."""
    onnxruntime: Any = importlib.import_module("onnxruntime")
    options = onnxruntime.SessionOptions()
    options.inter_op_num_threads = 1
    options.intra_op_num_threads = 1
    return onnxruntime.InferenceSession(
        str(path), sess_options=options, providers=["CPUExecutionProvider"]
    )


class VoiceDetector:
    """One take's detector: how likely each 32 ms holds a voice, heard once each, in order."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._state = np.zeros((2, 1, 128), dtype=np.float32)
        self._context = np.zeros(_CONTEXT, dtype=np.float32)
        self._rest = b""

    def hear(self, pcm: bytes) -> list[float]:
        """The likelihood of a voice in each whole window `pcm` completes."""
        audio = self._rest + pcm
        whole = len(audio) // WINDOW * WINDOW
        self._rest = audio[whole:]
        heard: list[float] = []
        for at in range(0, whole, WINDOW):
            window = np.frombuffer(audio[at : at + WINDOW], dtype=np.int16) / np.float32(32_768)
            feed = np.concatenate([self._context, window])[np.newaxis, :]
            likely, self._state = self._model.run(
                None, {"input": feed, "state": self._state, "sr": _RATE}
            )
            self._context = window[-_CONTEXT:]
            heard.append(float(likely[0][0]))
        return heard


class Voices:
    """Where one take holds a voice, in bytes into it, as far as its detector has heard. With no
    detector (its file missing, downloading or broken) all of it may be one, as before the
    detector: the model hears everything, and nothing is said to be checked."""

    def __init__(self, detector: VoiceDetector | None) -> None:
        self._detector = detector
        self._windows = 0
        self._speaking = False
        self._stretches: list[list[int]] = []

    @property
    def heard_to(self) -> int:
        return self._windows * WINDOW

    @property
    def checked(self) -> bool:
        """Whether a detector finds the voices, or all is taken for one."""
        return self._detector is not None

    def hear(self, pcm: bytes) -> None:
        if self._detector is None:
            return
        for likely in self._detector.hear(pcm):
            was = self._speaking
            self._speaking = likely >= _STARTS or (was and likely >= _ENDS)
            if self._speaking and was:
                self._stretches[-1][1] += 1
            elif self._speaking:
                self._stretches.append([self._windows, self._windows + 1])
            self._windows += 1

    def found(self, start: int, end: int) -> bool:
        """Whether a voice, or the audio around it the model hears with it, is in `start:end`."""
        if self._detector is None:
            return True
        return any(begun - PAD < end and start < ended + PAD for begun, ended in self._each_voice())

    def voice_end(self, start: int, end: int) -> int:
        """Byte offset where the last voice (plus `PAD`) overlapping `start:end` ends, clamped to
        `end`. Returns `start` when no voice overlaps, or `end` with no detector."""
        if self._detector is None:
            return end
        last = start
        for begun, ended in self._each_voice():
            if begun - PAD < end and start < ended + PAD:
                last = max(last, min(end, ended + PAD))
        return last

    def has_quiet_tail(self, at: int) -> bool:
        """Whether the detector has confirmed at least `PAD` of non-voice ending at `at`."""
        return self._detector is not None and at > 0 and not self.found(at - 1, at)

    def only_voice(self, start: int, pcm: bytes) -> bytes:
        """`pcm`, the take's audio from `start`, with all but its voices (and `PAD` around them)
        silenced."""
        if self._detector is None:
            return pcm
        kept = bytearray(len(pcm))
        for begun, ended in self._each_voice():
            begin = max(0, begun - PAD - start)
            end = min(len(pcm), max(0, ended + PAD - start))
            kept[begin:end] = pcm[begin:end]
        return bytes(kept)

    def quiet_to(self, no_words_to: int) -> int:
        """How far into the take nothing is left to make out, less `HOLD`: up to the start of its
        first voice that isn't over or that the model hasn't heard to its end with no words
        (`no_words_to`), else as far as the detector has heard. With no detector, as far as the
        model heard with no words."""
        if self._detector is None:
            return no_words_to
        for begun, ended in self._voices():
            if ended + QUIET_AFTER > self.heard_to or no_words_to < ended:
                return max(0, begun - HOLD)
        return max(0, self.heard_to - HOLD)

    def _each_voice(self) -> list[tuple[int, int]]:
        """Each stretch of voice, in bytes: one going on now ends where the detector has heard."""
        return [
            (begun * WINDOW, ended * WINDOW)
            for begun, ended in self._stretches
            if ended - begun >= _SHORTEST
        ]

    def _voices(self) -> list[tuple[int, int]]:
        """The stretches, with those under `QUIET_AFTER` apart as one voice."""
        voices: list[tuple[int, int]] = []
        for begun, ended in self._each_voice():
            if voices and begun - voices[-1][1] < QUIET_AFTER:
                voices[-1] = (voices[-1][0], ended)
            else:
                voices.append((begun, ended))
        return voices
