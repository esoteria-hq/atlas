"""Takes the far end's voice out of a meeting recording's microphone channel before it is heard
(docs/adr/2026-11-19-speaker-bleed-is-subtracted-never-muted.md)."""

import importlib
import logging
import tempfile
from collections.abc import Callable, Generator, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from itertools import chain
from pathlib import Path
from typing import IO, Any

import numpy as np
import numpy.typing as npt


def _load_pocketfft_umath() -> Any:
    try:
        return getattr(importlib.import_module("numpy.fft._pocketfft"), "pfu", None)
    except ImportError:
        return None


def _fallback_rfft(
    x: npt.NDArray[np.float64], _scale: float, *, out: npt.NDArray[np.complex128]
) -> None:
    out[:] = np.fft.rfft(x, axis=-1)


def _fallback_irfft(
    x: npt.NDArray[np.complex128], _scale: float, *, out: npt.NDArray[np.float64]
) -> None:
    out[:] = np.fft.irfft(x, axis=-1)


_PFU: Any = _load_pocketfft_umath()
_RFFT_EVEN: Callable[..., Any] = _PFU.rfft_n_even if _PFU is not None else _fallback_rfft
_IRFFT: Callable[..., Any] = _PFU.irfft if _PFU is not None else _fallback_irfft

logger = logging.getLogger(__name__)

RATE = 16_000
type Samples = npt.NDArray[np.float32]
type Stereo = npt.NDArray[np.int16]

# The bleed's delay is looked for in 1 s blocks of the system channel, up to 0.5 s late.
_BLOCK = RATE
_LONGEST = RATE // 2
# AAC codes the two channels together, so each carries a trace of the other at no delay.
_SHORTEST = int(0.003 * RATE)
# The search window's last 20 ms peak on their own, so they are left out.
_EDGE = int(0.02 * RATE)
# A block counts when the far end is talking in it (RMS of 16-bit samples).
_FAR_TALKING = 300.0
# The bleed's peak stands this many standard deviations above the rest of the lags.
_STANDS_OUT = 10.0
# Lags this close to the peak are its own width, left out of the rest.
_PEAK = 40
_DELAY_SPAN = 2 * (_BLOCK + _LONGEST)
_DELAY_BATCH = 1

# The canceller: blocks of 16 ms, a room's reflections up to 400 ms long.
_AHEAD = int(0.001 * RATE)
_STRETCH = 256
_STRETCHES = 25
# How far each block moves a learner toward the bleed it just missed: one fast, one slow.
_STEPS = (0.8, 0.1)
# Below this energy in a frequency band, a learning step is no larger than at this energy.
_FLOOR = 1e-2
# The filter learns only while the far end talks, or it would learn the user's voice as bleed.
_LEARNS_ABOVE = 100.0

# Keep recordings up to ~16 s (1 MB raw PCM) in RAM; spool longer ones to a temp file so peak
# memory stays flat even on multi-hour meetings.
_SPOOL_FRAMES = 262_144
_CHUNK_BLOCKS = 128
_CHUNK_FRAMES = _CHUNK_BLOCKS * _STRETCH
_READ_FRAMES = 32_768
_ENCODE_FRAMES = 16_384


def cancel_bleed(source: Path, target: Path) -> float | None:
    """Write `target` as 16 kHz stereo FLAC: `source`'s system channel (0) as it was, and its
    microphone channel (1) without the far end's voice coming back in through the speakers, or as
    recorded when it heard none. Every sample keeps its time. Returns how many seconds late the
    bleed came, or None when there was none. Raises ValueError for a recording that isn't stereo,
    and av's own error for audio it can't read; `target` is then incomplete."""
    import av

    with (
        cleaned_stereo(source) as (late, pieces),
        av.open(str(target), "w", format="flac") as written,
    ):
        # av's stubs leave its encoders' packets untyped.
        out: Any = written
        stream: Any = out.add_stream("flac", rate=RATE, layout="stereo")
        for stereo in pieces:
            if not len(stereo):
                continue
            for offset in range(0, len(stereo), _ENCODE_FRAMES):
                part = stereo[offset : offset + _ENCODE_FRAMES]
                frame = av.AudioFrame.from_ndarray(
                    part.reshape(1, -1), format="s16", layout="stereo"
                )
                frame.sample_rate = RATE
                for packet in stream.encode(frame):
                    out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)
    return late


@contextmanager
def cleaned_stereo(source: Path) -> Generator[tuple[float | None, Iterator[Stereo]]]:
    """Decode `source` once, detect bleed delay, and yield `(late_seconds, stereo_pieces)` where
    `stereo_pieces` streams cleaned 16 kHz int16 stereo arrays without a temporary FLAC file."""
    decoded = _DecodedStereo()
    detector = _DelayDetector()
    try:
        for piece in stereo_samples(source):
            if not len(piece):
                continue
            detector.feed(piece)
            decoded.append(piece)
        late = detector.finish()
        if late is None:
            logger.info("No speaker bleed heard in %s; its mic is kept as recorded", source.name)
            yield None, decoded.iter_chunks()
            return
        logger.info(
            "Speaker bleed in %s came %d ms late; subtracted", source.name, late * 1000 // RATE
        )
        yield late / RATE, _clean_decoded(decoded, max(0, late - _AHEAD))
    finally:
        decoded.close()


def _clean_decoded(decoded: "_DecodedStereo", starts: int) -> Iterator[Stereo]:
    canceller = _Canceller()
    if decoded.total_frames == 0:
        return
    in_mem = decoded.as_array()
    if in_mem is not None and type(canceller).stretch is _ORIGINAL_STRETCH:
        # Short recording in RAM: compute far-end STFT once and share across both passes.
        yield _run_two_pass_array(in_mem, starts, canceller)
        return
    for _ in _subtracted(decoded.iter_chunks(), starts, canceller):
        pass
    yield from _subtracted(decoded.iter_chunks(), starts, canceller)


def _is_native_stereo(frame: Any) -> bool:
    return bool(
        frame.format.name == "s16" and frame.layout.name == "stereo" and frame.sample_rate == RATE
    )


def _frame_to_stereo(frame: Any) -> Stereo | None:
    if not frame.samples:
        return None
    interleaved = np.frombuffer(frame.planes[0], np.int16, count=frame.samples * 2).copy()
    return interleaved.reshape(-1, 2)


def _yield_resampled(resampler: Any, frame: Any) -> Iterator[Stereo]:
    for part in resampler.resample(frame):
        stereo = _frame_to_stereo(part)
        if stereo is not None:
            yield stereo


def stereo_samples(source: Path) -> Iterator[Stereo]:
    """`source` as 16 kHz 16-bit stereo, a piece at a time: (samples, 2) arrays."""
    import av

    with av.open(str(source)) as recording:
        heard = recording.streams.audio[0]
        if heard.channels != 2:
            raise ValueError(f"A meeting recording is stereo; this one has {heard.channels}.")
        resampler: Any = None
        for frame in recording.decode(heard):
            if resampler is None and _is_native_stereo(frame):
                stereo = _frame_to_stereo(frame)
                if stereo is not None:
                    yield stereo
                continue
            if resampler is None:
                resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
            yield from _yield_resampled(resampler, frame)
        if resampler is not None:
            yield from _yield_resampled(resampler, None)


@contextmanager
def _spool_file() -> Generator[IO[bytes]]:
    with tempfile.TemporaryFile() as spool:
        yield spool


class _DecodedStereo:
    """Single-decode stereo PCM buffer: stays in RAM for short clips, spools to disk when long."""

    def __init__(self) -> None:
        self._pieces: list[Stereo] = []
        self._stack = ExitStack()
        self._file: IO[bytes] | None = None
        self.total_frames = 0

    def append(self, piece: Stereo) -> None:
        if not len(piece):
            return
        n = len(piece)
        if self._file is not None:
            self._file.write(memoryview(np.ascontiguousarray(piece)).cast("B"))
            self.total_frames += n
            return
        if self.total_frames + n > _SPOOL_FRAMES:
            spool = self._stack.enter_context(_spool_file())
            for existing in self._pieces:
                spool.write(memoryview(np.ascontiguousarray(existing)).cast("B"))
            self._pieces.clear()
            spool.write(memoryview(np.ascontiguousarray(piece)).cast("B"))
            self._file = spool
            self.total_frames += n
            return
        self._pieces.append(piece)
        self.total_frames += n

    def as_array(self) -> Stereo | None:
        if self._file is not None:
            return None
        if not self._pieces:
            return np.zeros((0, 2), np.int16)
        if len(self._pieces) == 1:
            return self._pieces[0]
        joined = np.concatenate(self._pieces, axis=0)
        self._pieces = [joined]
        return joined

    def iter_chunks(self) -> Iterator[Stereo]:
        if self._file is None:
            arr = self.as_array()
            if arr is not None and len(arr):
                yield arr
            return
        self._file.seek(0)
        byte_chunk = _READ_FRAMES * 4
        while True:
            raw = self._file.read(byte_chunk)
            if not raw:
                break
            yield np.frombuffer(raw, np.int16).reshape(-1, 2)

    def close(self) -> None:
        self._pieces.clear()
        self._stack.close()
        self._file = None


class _DelayDetector:
    """Online phase-only cross-correlation delay detector with a single final `irfft`."""

    def __init__(self) -> None:
        self._chunks: list[Stereo] = []
        self._buffered = 0
        self._total_spec = np.zeros(_DELAY_SPAN // 2 + 1, dtype=np.complex128)
        self._blocks = 0
        self._flush_at = _DELAY_BATCH * _BLOCK + _LONGEST

    def feed(self, piece: Stereo) -> None:
        if not len(piece):
            return
        self._chunks.append(piece)
        self._buffered += len(piece)
        if self._buffered >= self._flush_at:
            self._flush()

    def _flush(self) -> None:
        if self._buffered < _BLOCK + _LONGEST:
            return
        buf = self._chunks[0] if len(self._chunks) == 1 else np.concatenate(self._chunks, axis=0)
        n_blocks = (len(buf) - _LONGEST) // _BLOCK
        if n_blocks > 0:
            sys_blocks = buf[: n_blocks * _BLOCK, 0].reshape(n_blocks, _BLOCK).astype(np.float32)
            rms = np.sqrt(np.mean(sys_blocks * sys_blocks, axis=1))
            active = np.flatnonzero(rms >= _FAR_TALKING)
            if active.size:
                mic_col = buf[:, 1]
                s0 = mic_col.strides[0]
                mic_win = np.lib.stride_tricks.as_strided(
                    mic_col,
                    shape=(n_blocks, _BLOCK + _LONGEST),
                    strides=(_BLOCK * s0, s0),
                )
                eps = np.float32(1e-9)
                for i0 in range(0, active.size, _DELAY_BATCH):
                    idx = active[i0 : i0 + _DELAY_BATCH]
                    s_batch = sys_blocks[idx]
                    m_batch = mic_win[idx].astype(np.float32)
                    cross = np.fft.rfft(m_batch, _DELAY_SPAN, axis=1) * np.conj(
                        np.fft.rfft(s_batch, _DELAY_SPAN, axis=1)
                    )
                    cross /= np.abs(cross) + eps
                    self._total_spec += np.sum(cross, axis=0)
                self._blocks += int(active.size)
            tail = buf[n_blocks * _BLOCK :].copy()
            self._chunks = [tail]
            self._buffered = len(tail)

    def finish(self) -> int | None:
        self._flush()
        self._chunks.clear()
        self._buffered = 0
        if not self._blocks:
            return None
        total = np.fft.irfft(self._total_spec, _DELAY_SPAN)[:_LONGEST]
        lags = total[_SHORTEST : _LONGEST - _EDGE]
        peak = int(np.argmax(lags))
        rest = np.delete(lags, slice(max(0, peak - _PEAK), peak + _PEAK))
        stands_out = (lags[peak] - rest.mean()) / (rest.std() + 1e-12)
        return peak + _SHORTEST if stands_out >= _STANDS_OUT else None


def _subtracted(heard: Iterator[Stereo], late: int, canceller: "_Canceller") -> Iterator[Stereo]:
    canceller.start()
    use_fast = type(canceller).stretch is _ORIGINAL_STRETCH
    pending_chunks: list[Stereo] = []
    pending_len = 0
    ref_chunks: list[npt.NDArray[np.float64]] = [np.zeros(late, dtype=np.float64)] if late else []
    scale = 1.0 / 32768.0

    for piece in chain(heard, [None]):
        if piece is not None:
            if not len(piece):
                continue
            pending_chunks.append(piece)
            pending_len += len(piece)
            ref_chunks.append(piece[:, 0].astype(np.float64) * scale)
            if pending_len < _CHUNK_FRAMES:
                continue
        if not pending_len:
            continue
        pending = (
            pending_chunks[0]
            if len(pending_chunks) == 1
            else np.concatenate(pending_chunks, axis=0)
        )
        reference = ref_chunks[0] if len(ref_chunks) == 1 else np.concatenate(ref_chunks, axis=0)
        whole = pending_len if piece is None else (pending_len // _STRETCH) * _STRETCH
        if not whole:
            pending_chunks = [pending]
            ref_chunks = [reference]
            continue
        stereo = pending[:whole].copy()
        padded = -whole % _STRETCH
        n_blocks = (whole + padded) // _STRETCH
        if padded:
            far = np.zeros(whole + padded, dtype=np.float64)
            far[:whole] = reference[:whole]
            near = np.zeros(whole + padded, dtype=np.float64)
            near[:whole] = stereo[:, 1].astype(np.float64) * scale
        else:
            far = np.ascontiguousarray(reference[:whole], dtype=np.float64)
            near = stereo[:, 1].astype(np.float64) * scale
        if use_fast:
            kept = canceller.process_blocks(
                far.reshape(n_blocks, _STRETCH), near.reshape(n_blocks, _STRETCH)
            ).ravel()[:whole]
        else:
            kept = np.concatenate(
                [
                    canceller.stretch(far[i : i + _STRETCH], near[i : i + _STRETCH])
                    for i in range(0, len(near), _STRETCH)
                ]
            )[:whole]
        stereo[:, 1] = np.clip(np.rint(kept.astype(np.float64) * 32768.0), -32768, 32767)
        rem_p = pending[whole:]
        rem_r = reference[whole:]
        pending_chunks = [rem_p] if len(rem_p) else []
        pending_len = len(rem_p)
        ref_chunks = [rem_r] if len(rem_r) else []
        yield stereo


@dataclass(frozen=True, slots=True)
class _PreparedChunk:
    n_blocks: int
    f_rev: npt.NDArray[np.complex128]
    f_conj_rev: npt.NDArray[np.complex128]
    far_silent: list[bool]
    step_inv_energy: npt.NDArray[np.float64]
    talking: list[bool]


def _prepare_far_features(
    far_ext: npt.NDArray[np.float64],
    far_hist: npt.NDArray[np.complex128],
    n_blocks: int,
) -> tuple[_PreparedChunk, npt.NDArray[np.complex128]]:
    """Precompute batched far-end STFT, reversed sliding views, rolling inverse energy, and
    talking flags for `n_blocks` blocks."""
    bins = _STRETCH + 1
    stride = far_ext.strides[0]
    far_win = np.lib.stride_tricks.as_strided(
        far_ext, shape=(n_blocks, 2 * _STRETCH), strides=(_STRETCH * stride, stride)
    )
    far_spec = np.empty((n_blocks, bins), dtype=np.complex128)
    _RFFT_EVEN(far_win, 1.0, out=far_spec)

    f_full = np.empty((n_blocks + _STRETCHES - 1, bins), dtype=np.complex128)
    f_full[: _STRETCHES - 1] = far_hist
    f_full[_STRETCHES - 1 :] = far_spec
    next_hist = f_full[n_blocks:].copy()

    f_rev = np.ascontiguousarray(f_full[::-1])
    f_conj_rev = np.conj(f_rev)

    pow_all = f_full.real * f_full.real + f_full.imag * f_full.imag
    cs = np.zeros((n_blocks + _STRETCHES, bins), dtype=np.float64)
    np.cumsum(pow_all, axis=0, out=cs[1:])
    raw_energy = cs[_STRETCHES:] - cs[:-_STRETCHES]
    far_silent: list[bool] = (np.max(raw_energy, axis=1) == 0.0).tolist()
    inv_energy = 1.0 / (raw_energy + _STRETCHES * _FLOOR)
    steps_arr = np.array(_STEPS, dtype=np.float64)[:, None]
    step_inv_energy = inv_energy[:, None, :] * steps_arr[None, :, :]

    far_blocks = far_ext[_STRETCH:].reshape(n_blocks, _STRETCH)
    talking: list[bool] = (
        np.sqrt(np.mean(far_blocks * far_blocks, axis=1)) * 32768.0 >= _LEARNS_ABOVE
    ).tolist()
    chunk = _PreparedChunk(n_blocks, f_rev, f_conj_rev, far_silent, step_inv_energy, talking)
    return chunk, next_hist


def _run_two_pass_array(stereo: Stereo, starts: int, canceller: "_Canceller") -> Stereo:
    """Two-pass cancellation over an in-memory stereo array, computing far-end STFT once."""
    total_n = len(stereo)
    n_blocks = (total_n + _STRETCH - 1) // _STRETCH
    padded_len = n_blocks * _STRETCH
    scale = 1.0 / 32768.0

    far_ext = np.zeros(padded_len + _STRETCH, dtype=np.float64)
    copy_far = max(0, total_n - starts)
    if copy_far > 0:
        far_ext[_STRETCH + starts : _STRETCH + starts + copy_far] = stereo[:copy_far, 0] * scale
    near_all = np.zeros(padded_len, dtype=np.float64)
    near_all[:total_n] = stereo[:, 1] * scale
    near_blocks = near_all.reshape(n_blocks, _STRETCH)

    zero_hist = np.zeros((_STRETCHES - 1, _STRETCH + 1), dtype=np.complex128)
    chunk, _next_hist = _prepare_far_features(far_ext, zero_hist, n_blocks)

    canceller.start()
    canceller.run_prepared(chunk, near_blocks, write_out=False)
    canceller.start()
    out_mic = canceller.run_prepared(chunk, near_blocks, write_out=True)
    assert out_mic is not None
    cleaned = stereo.copy()
    kept = out_mic.ravel()[:total_n]
    cleaned[:, 1] = np.clip(np.rint(kept.astype(np.float64) * 32768.0), -32768, 32767)
    return cleaned


class _Canceller:
    """A partitioned-block frequency-domain adaptive filter (as in Speex's and WebRTC's linear
    stage) whose estimate of the bleed is subtracted from the mic."""

    def __init__(self) -> None:
        bins = _STRETCH + 1
        # Row 0: active subtraction weights (`_used`); rows 1..2: fast and slow learners.
        self._weights = np.zeros((3, _STRETCHES, bins), dtype=np.complex128)
        self._missed_used = 0.0
        self._missed_l0 = 0.0
        self._missed_l1 = 0.0
        # Tracks when row 0 matches all zeros (0), row 1 (1), or row 2 (2), else -1.
        self._used_src = 0
        self._far_hist = np.zeros((_STRETCHES - 1, bins), dtype=np.complex128)
        self._last = np.zeros(_STRETCH, dtype=np.float64)
        self._blocks = 0

        # Reusable scratch buffers to keep the hot loop allocation-free and L2-resident.
        self._mul_buf = np.empty((3, _STRETCHES, bins), dtype=np.complex128)
        self._y_buf = np.empty((3, bins), dtype=np.complex128)
        self._est_full = np.empty((3, 2 * _STRETCH), dtype=np.float64)
        self._missed_pad = np.zeros((3, 2 * _STRETCH), dtype=np.float64)
        self._e_buf = np.empty(3, dtype=np.float64)
        self._spec_l = np.empty((2, bins), dtype=np.complex128)
        self._scale_l = np.empty((2, bins), dtype=np.complex128)
        self._taps_buf = np.empty((2, 2 * _STRETCH), dtype=np.float64)
        self._w_one_buf = np.empty((2, bins), dtype=np.complex128)

    def start(self) -> None:
        """Begin a pass over the recording: what it learned stays, the far end heard so far goes."""
        self._far_hist[:] = 0
        self._last[:] = 0

    def stretch(self, far: npt.NDArray[np.float64], mic: npt.NDArray[np.float64]) -> Samples:
        """The next `_STRETCH` samples of the mic, the bleed `far` explains subtracted."""
        return self.process_blocks(far.reshape(1, _STRETCH), mic.reshape(1, _STRETCH))[0]

    def process_blocks(
        self,
        far_blocks: npt.NDArray[np.float64],
        near_blocks: npt.NDArray[np.float64],
    ) -> npt.NDArray[np.float32]:
        """Process a contiguous batch of `_STRETCH`-sample blocks, preserving exact causal state."""
        n_blocks = far_blocks.shape[0]
        far_ext = np.empty((n_blocks + 1) * _STRETCH, dtype=np.float64)
        far_ext[:_STRETCH] = self._last
        far_ext[_STRETCH:] = far_blocks.ravel()
        self._last[:] = far_blocks[-1]

        chunk, next_hist = _prepare_far_features(far_ext, self._far_hist, n_blocks)
        self._far_hist[:] = next_hist
        out_mic = self.run_prepared(chunk, near_blocks, write_out=True)
        assert out_mic is not None
        return out_mic

    def run_prepared(
        self,
        chunk: _PreparedChunk,
        near_blocks: npt.NDArray[np.float64],
        *,
        write_out: bool,
    ) -> npt.NDArray[np.float32] | None:
        n_blocks = chunk.n_blocks
        f_rev = chunk.f_rev
        f_conj_rev = chunk.f_conj_rev
        far_silent = chunk.far_silent
        step_inv_energy = chunk.step_inv_energy
        talking = chunk.talking

        m_parts = _STRETCHES
        out_mic = np.empty((n_blocks, _STRETCH), dtype=np.float32) if write_out else None
        est_tail = self._est_full[:, _STRETCH:]
        missed_tail = self._missed_pad[:, _STRETCH:]
        e_buf = self._e_buf
        sub = np.subtract
        vecdot = np.vecdot
        dot = np.dot

        for b in range(n_blocks):
            mic_b = near_blocks[b]
            if far_silent[b]:
                if out_mic is not None:
                    out_mic[b] = mic_b
                e = float(dot(mic_b, mic_b))
                self._missed_used = 0.9 * self._missed_used + 0.1 * e
                self._missed_l0 = 0.9 * self._missed_l0 + 0.1 * e
                self._missed_l1 = 0.9 * self._missed_l1 + 0.1 * e
            else:
                s = n_blocks - 1 - b
                self._estimate_block(f_rev[s : s + m_parts])
                sub(mic_b, est_tail, out=missed_tail)
                if out_mic is not None:
                    out_mic[b] = missed_tail[0]
                vecdot(missed_tail, missed_tail, out=e_buf)
                e0, e1, e2 = e_buf.tolist()
                self._missed_used = 0.9 * self._missed_used + 0.1 * e0
                self._missed_l0 = 0.9 * self._missed_l0 + 0.1 * e1
                self._missed_l1 = 0.9 * self._missed_l1 + 0.1 * e2
                if talking[b]:
                    self._learn_block(f_conj_rev[s : s + m_parts], step_inv_energy[b])
            self._select_weights()
            self._blocks += 1

        return out_mic

    def _estimate_block(self, far_w: npt.NDArray[np.complex128]) -> None:
        inv_2n = 1.0 / (2 * _STRETCH)
        used_src = self._used_src
        if used_src == -1:
            np.multiply(self._weights, far_w, out=self._mul_buf)
            np.add.reduce(self._mul_buf, axis=1, out=self._y_buf)
            _IRFFT(self._y_buf, inv_2n, out=self._est_full)
            return
        mul_buf2 = self._mul_buf[:2]
        y_buf2 = self._y_buf[1:]
        est_full2 = self._est_full[1:]
        np.multiply(self._weights[1:], far_w, out=mul_buf2)
        np.add.reduce(mul_buf2, axis=1, out=y_buf2)
        _IRFFT(y_buf2, inv_2n, out=est_full2)
        est_tail = self._est_full[:, _STRETCH:]
        if used_src == 0:
            est_tail[0] = 0.0
        else:
            est_tail[0] = est_tail[used_src]

    def _learn_block(
        self,
        far_cw: npt.NDArray[np.complex128],
        step_inv: npt.NDArray[np.float64],
    ) -> None:
        inv_2n = 1.0 / (2 * _STRETCH)
        w_learners = self._weights[1:]
        mul_buf2 = self._mul_buf[:2]
        _RFFT_EVEN(self._missed_pad[1:], 1.0, out=self._spec_l)
        np.multiply(self._spec_l, step_inv, out=self._scale_l)
        np.multiply(far_cw, self._scale_l[:, None, :], out=mul_buf2)
        np.add(w_learners, mul_buf2, out=w_learners)
        one = self._blocks % _STRETCHES
        self._w_one_buf[:] = w_learners[:, one, :]
        _IRFFT(self._w_one_buf, inv_2n, out=self._taps_buf)
        self._taps_buf[:, _STRETCH:] = 0.0
        _RFFT_EVEN(self._taps_buf, 1.0, out=self._w_one_buf)
        w_learners[:, one, :] = self._w_one_buf
        if self._used_src > 0:
            self._used_src = -1

    def _select_weights(self) -> None:
        w_all = self._weights
        m_used = self._missed_used
        m0 = self._missed_l0
        m1 = self._missed_l1
        used_src = self._used_src
        thresh = 4.0 * m_used + 1e-12
        if m0 > thresh:
            w_all[1] = w_all[0]
            m0 = m_used
            if used_src == -1:
                used_src = 1
        if m1 > thresh:
            w_all[2] = w_all[0]
            m1 = m_used
            if used_src == -1:
                used_src = 2
        if m0 <= m1:
            if m0 < 0.9 * m_used:
                w_all[0] = w_all[1]
                m_used = m0
                used_src = 1
        elif m1 < 0.9 * m_used:
            w_all[0] = w_all[2]
            m_used = m1
            used_src = 2
        self._missed_used = m_used
        self._missed_l0 = m0
        self._missed_l1 = m1
        self._used_src = used_src


_ORIGINAL_STRETCH = _Canceller.stretch
