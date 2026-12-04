"""Takes the far end's voice out of a meeting recording's microphone channel before it is heard:
first finds how late the speakers' sound reaches the mic (`_bleed_delay`), then subtracts that
bleed and nothing else (`_Canceller`), so the user's own words stay while the far end talks over
them. A mic that heard no bleed is kept as recorded
(docs/adr/2026-11-19-speaker-bleed-is-subtracted-never-muted.md)."""

import logging
from collections.abc import Iterator
from itertools import chain
from pathlib import Path
from typing import Any

import av
import numpy as np
import numpy.typing as npt

logger = logging.getLogger(__name__)

RATE = 16_000
type Samples = npt.NDArray[np.float32]
type Stereo = npt.NDArray[np.int16]

# The bleed's delay is looked for in 1 s blocks of the system channel, up to 0.5 s late.
_BLOCK = RATE
_LONGEST = RATE // 2
# AAC codes a recording's two channels together, so each carries a trace of the other at no delay;
# no speaker plays back into a mic sooner than this.
_SHORTEST = int(0.003 * RATE)
# The search window's last 20 ms are left out because they peak on their own: before they were,
# 3 minutes of a headphones recording, with no bleed, peaked at 499.9 ms, the window's last lag,
# scoring 20 (`_STANDS_OUT`), and would have been taken for bleed.
_EDGE = int(0.02 * RATE)
# A block counts when the far end is talking in it (RMS of 16-bit samples).
_FAR_TALKING = 300.0
# The bleed's peak stands this many standard deviations above the rest of the lags. Measured: 17
# and up with bleed, 5 and under with headphones, on calls of a minute to 36 minutes.
_STANDS_OUT = 10.0
# Lags this close to the peak are its own width, left out of the rest.
_PEAK = 40

# The canceller: blocks of 16 ms, a room's reflections up to 400 ms long.
# Its filter starts this much before the delay found: sound reaching the mic between two samples
# spreads over the samples on both sides, and the filter can't reach those before its start.
_AHEAD = int(0.001 * RATE)
_STRETCH = 256
_STRETCHES = 25
# How far each block moves a learner toward the bleed it just missed: fast for a short call, slow
# for one where the user talks over most of what the far end says.
_STEPS = (0.8, 0.1)
# Below this energy in a frequency band, a learning step is no larger than at this energy.
_FLOOR = 1e-2
# The filter learns only while the far end talks (RMS of 16-bit samples): learning while only the
# user talks would turn their voice into the bleed's shape.
_LEARNS_ABOVE = 100.0


def cancel_bleed(source: Path, target: Path) -> float | None:
    """Write `target` as 16 kHz stereo FLAC: `source`'s system channel (0) as it was, and its
    microphone channel (1) without the far end's voice coming back in through the speakers, or as
    recorded when it heard none. Every sample keeps its time. Returns how many seconds late the
    bleed came, or None when there was none. Raises ValueError for a recording that isn't stereo,
    and av's own error for audio it can't read; `target` is then incomplete."""
    late = _bleed_delay(stereo_samples(source))
    with av.open(str(target), "w", format="flac") as written:
        # av's stubs leave its encoders' packets untyped.
        out: Any = written
        stream: Any = out.add_stream("flac", rate=RATE, layout="stereo")
        heard = stereo_samples(source)
        if late is not None:
            # A first pass only learns the room, so the second subtracts from its first second on.
            canceller = _Canceller()
            starts = max(0, late - _AHEAD)
            for _ in _subtracted(heard, starts, canceller):
                pass
            heard = _subtracted(stereo_samples(source), starts, canceller)
        for stereo in heard:
            frame = av.AudioFrame.from_ndarray(stereo.reshape(1, -1), format="s16", layout="stereo")
            frame.sample_rate = RATE
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    if late is None:
        logger.info("No speaker bleed heard in %s; its mic is kept as recorded", source.name)
        return None
    logger.info("Speaker bleed in %s came %d ms late; subtracted", source.name, late * 1000 // RATE)
    return late / RATE


def stereo_samples(source: Path) -> Iterator[Stereo]:
    """`source` as 16 kHz 16-bit stereo, a piece at a time: (samples, 2) arrays."""
    with av.open(str(source)) as recording:
        heard = recording.streams.audio[0]
        if heard.channels != 2:
            raise ValueError(f"A meeting recording is stereo; this one has {heard.channels}.")
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        for frame in chain(recording.decode(heard), [None]):
            for part in resampler.resample(frame):
                interleaved = np.frombuffer(bytes(part.planes[0])[: part.samples * 4], np.int16)
                yield interleaved.reshape(-1, 2)


def _bleed_delay(heard: Iterator[Stereo]) -> int | None:
    """How many samples late the system channel's sound reaches the mic, or None when it doesn't:
    the phase-only cross-correlation of each block where the far end talks, summed over the whole
    recording, so steady bleed builds one peak and chance likeness averages out."""
    total = np.zeros(_LONGEST)
    blocks = 0
    pending = np.zeros((0, 2), np.int16)
    span = 2 * (_BLOCK + _LONGEST)
    for piece in heard:
        pending = np.concatenate([pending, piece])
        while len(pending) >= _BLOCK + _LONGEST:
            system = pending[:_BLOCK, 0].astype(np.float32)
            if np.sqrt(np.mean(system**2)) >= _FAR_TALKING:
                mic = pending[: _BLOCK + _LONGEST, 1].astype(np.float32)
                cross = np.fft.rfft(mic, span) * np.conj(np.fft.rfft(system, span))
                total += np.fft.irfft(cross / (np.abs(cross) + 1e-9), span)[:_LONGEST]
                blocks += 1
            pending = pending[_BLOCK:]
    if not blocks:
        return None
    lags = total[_SHORTEST : _LONGEST - _EDGE]
    peak = int(np.argmax(lags))
    rest = np.delete(lags, slice(max(0, peak - _PEAK), peak + _PEAK))
    stands_out = (lags[peak] - rest.mean()) / (rest.std() + 1e-12)
    return peak + _SHORTEST if stands_out >= _STANDS_OUT else None


def _subtracted(heard: Iterator[Stereo], late: int, canceller: "_Canceller") -> Iterator[Stereo]:
    """`heard` with the system channel's sound, `late` samples later, subtracted from the mic by
    `canceller`, which goes on learning; each mic sample keeps its time beside its system sample."""
    canceller.start()
    reference = np.zeros(late)
    pending = np.zeros((0, 2), np.int16)
    for piece in chain(heard, [None]):
        if piece is not None:
            pending = np.concatenate([pending, piece])
            reference = np.concatenate([reference, piece[:, 0] / 32768])
        whole = len(pending) if piece is None else len(pending) // _STRETCH * _STRETCH
        if not whole:
            continue
        stereo = pending[:whole].copy()
        mic = stereo[:, 1] / 32768
        padded = -whole % _STRETCH
        far = np.concatenate([reference[:whole], np.zeros(padded)])
        near = np.concatenate([mic, np.zeros(padded)])
        kept = np.concatenate(
            [
                canceller.stretch(far[i : i + _STRETCH], near[i : i + _STRETCH])
                for i in range(0, len(near), _STRETCH)
            ]
        )[:whole]
        stereo[:, 1] = np.clip(np.rint(kept * 32768), -32768, 32767)
        pending, reference = pending[whole:], reference[whole:]
        yield stereo


class _Canceller:
    """One long adaptive filter, a partitioned-block frequency-domain filter (as in Speex's and
    WebRTC's linear stage), whose estimate of the bleed is subtracted from the mic, and nothing else
    is done to it. Two copies learn from every block the far end talks in, one fast for a short
    call and one slow that still learns while the user talks over the far end; the weights that are
    subtracted are taken from whichever has lately missed less of the bleed, and given back to one
    that goes astray, so a stretch of the user talking never reaches the transcript as bleed."""

    def __init__(self) -> None:
        bins = _STRETCH + 1
        self._learners = [_Learner(step, bins) for step in _STEPS]
        self._used = np.zeros((_STRETCHES, bins), complex)
        self._missed_used = 0.0
        self._far = np.zeros((_STRETCHES, bins), complex)
        self._last = np.zeros(_STRETCH)
        self._blocks = 0

    def start(self) -> None:
        """Begin a pass over the recording: what it learned stays, the far end heard so far goes."""
        self._far[:] = 0
        self._last = np.zeros(_STRETCH)

    def stretch(self, far: npt.NDArray[np.float64], mic: npt.NDArray[np.float64]) -> Samples:
        """The next `_STRETCH` samples of the mic, the bleed `far` explains subtracted."""
        self._far[1:] = self._far[:-1]
        self._far[0] = np.fft.rfft(np.concatenate([self._last, far]))
        self._last = far
        used = mic - self._estimate(self._used)
        self._missed_used = _smoothed(self._missed_used, used)
        talking = bool(np.sqrt(np.mean(far**2)) * 32768 >= _LEARNS_ABOVE)
        energy = np.sum(np.abs(self._far) ** 2, axis=0) + _STRETCHES * _FLOOR
        for learner in self._learners:
            missed = mic - self._estimate(learner.weights)
            learner.missed = _smoothed(learner.missed, missed)
            if talking:
                learner.learn(self._far, missed, energy, self._blocks % _STRETCHES)
            if learner.missed > 4 * self._missed_used + 1e-12:
                learner.weights, learner.missed = self._used.copy(), self._missed_used
        best = min(self._learners, key=lambda learner: learner.missed)
        # What each misses includes the user's voice, so while the user talks over the far end a
        # filter that leaves half the bleed shows as missing only a little less: a steady 10% less
        # is enough to take its weights.
        if best.missed < 0.9 * self._missed_used:
            self._used, self._missed_used = best.weights.copy(), best.missed
        self._blocks += 1
        return used.astype(np.float32)

    def _estimate(self, weights: npt.NDArray[np.complex128]) -> npt.NDArray[np.float64]:
        return np.fft.irfft(np.sum(weights * self._far, axis=0))[_STRETCH:]


class _Learner:
    """One copy of the filter's weights, learning at its own step, and how much it has lately
    missed."""

    def __init__(self, step: float, bins: int) -> None:
        self.step = step
        self.weights = np.zeros((_STRETCHES, bins), complex)
        self.missed = 0.0

    def learn(
        self,
        far: npt.NDArray[np.complex128],
        missed: npt.NDArray[np.float64],
        energy: npt.NDArray[np.float64],
        one: int,
    ) -> None:
        """Move toward the bleed it just missed, scaled by the far end's energy in each band; then
        keep stretch `one`'s weights to a linear filter, one stretch a block in turn, enough to
        keep them all so."""
        spectrum = np.fft.rfft(np.concatenate([np.zeros(_STRETCH), missed]))
        self.weights += self.step * np.conj(far) * spectrum / energy
        taps = np.fft.irfft(self.weights[one])
        taps[_STRETCH:] = 0
        self.weights[one] = np.fft.rfft(taps)


def _smoothed(average: float, missed: npt.NDArray[np.float64]) -> float:
    return 0.9 * average + 0.1 * float(np.sum(missed**2))
