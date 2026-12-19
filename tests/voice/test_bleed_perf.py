"""Performance invariants and exact-parity regression tests for speaker bleed cancellation."""

import array
import math
import wave
from pathlib import Path
from typing import Any

import av
import numpy as np
import numpy.typing as npt
import pytest

from atlas.voice import bleed, local_meeting_stt
from tests.voice.audio import RATE, read, voice, write


def _synthetic_meeting_arrays(
    seconds: float = 6.0, extra_samples: int = 0
) -> tuple[npt.NDArray[np.int16], npt.NDArray[np.float64], npt.NDArray[np.bool_]]:
    """Deterministic stereo recording with far-end speech, delayed room bleed (45 ms),
    near-end speech, and silent gaps."""
    rng = np.random.default_rng(42)
    n = int(seconds * RATE) + extra_samples
    t = np.arange(n, dtype=np.float64) / RATE

    far_env = np.zeros(n, dtype=np.float64)
    for start_s, end_s in ((0.4, 2.6), (3.4, 5.2)):
        i0, i1 = min(n, int(start_s * RATE)), min(n, int(end_s * RATE))
        if i1 > i0:
            far_env[i0:i1] = np.maximum(0.0, 0.55 + 0.45 * np.sin(2.0 * np.pi * 3.7 * t[i0:i1]))
    phase_far = np.cumsum(2.0 * np.pi * (145.0 + 25.0 * np.sin(2.0 * np.pi * 0.9 * t)) / RATE)
    far_sig = far_env * (
        0.65 * (0.5 * np.sin(phase_far) + 0.35 * np.sin(2.0 * phase_far + 0.4))
        + 0.55 * rng.normal(0.0, 0.28, size=n)
    )
    far_sig *= 4500.0 / (np.sqrt(np.mean(far_sig[far_env > 0.1] ** 2)) + 1e-9)

    near_env = np.zeros(n, dtype=np.float64)
    for start_s, end_s in ((2.0, 3.8),):
        i0, i1 = min(n, int(start_s * RATE)), min(n, int(end_s * RATE))
        if i1 > i0:
            near_env[i0:i1] = np.maximum(0.0, 0.55 + 0.45 * np.sin(2.0 * np.pi * 4.3 * t[i0:i1]))
    phase_near = np.cumsum(2.0 * np.pi * (210.0 + 30.0 * np.sin(2.0 * np.pi * 1.1 * t)) / RATE)
    near_clean = near_env * (
        0.75 * (0.55 * np.sin(phase_near) + 0.30 * np.sin(2.0 * phase_near + 0.7))
        + 0.25 * rng.normal(0.0, 0.2, size=n)
    )
    near_clean *= 3600.0 / (np.sqrt(np.mean(near_clean[near_env > 0.1] ** 2)) + 1e-9)

    bleed_sig = np.zeros(n, dtype=np.float64)
    for delay_samp, gain in ((720, 0.45), (832, 0.20), (1008, 0.10)):
        if delay_samp < n:
            bleed_sig[delay_samp:] += gain * far_sig[:-delay_samp]

    mic_sig = near_clean + bleed_sig + rng.normal(0.0, 12.0, size=n)
    stereo = np.stack(
        [
            np.clip(np.rint(far_sig), -32768, 32767).astype(np.int16),
            np.clip(np.rint(mic_sig), -32768, 32767).astype(np.int16),
        ],
        axis=1,
    )
    far_only = (far_env > 0.2) & (near_env == 0.0)
    return stereo, near_clean, far_only


def _write_stereo_flac(path: Path, stereo: npt.NDArray[np.int16]) -> None:
    write(
        path,
        [array.array("h", stereo[:, 0].tobytes()), array.array("h", stereo[:, 1].tobytes())],
        "flac",
    )


def _reference_two_pass_fdaf(stereo: npt.NDArray[np.int16], starts: int) -> npt.NDArray[np.int16]:
    """Textbook unoptimized reference implementation of the two-pass partitioned-block FDAF."""
    stretch = bleed._STRETCH  # pyright: ignore[reportPrivateUsage] - reference filter constant
    stretches = bleed._STRETCHES  # pyright: ignore[reportPrivateUsage] - reference filter constant
    steps = bleed._STEPS  # pyright: ignore[reportPrivateUsage] - reference filter constant
    floor = bleed._FLOOR  # pyright: ignore[reportPrivateUsage] - reference filter constant
    above = bleed._LEARNS_ABOVE  # pyright: ignore[reportPrivateUsage] - reference learning level
    bins = stretch + 1

    used_w = np.zeros((stretches, bins), np.complex128)
    learners_w = [np.zeros((stretches, bins), np.complex128) for _ in steps]
    missed_used = 0.0
    learners_m = [0.0 for _ in steps]
    blocks = 0

    total = len(stereo)
    padded = -total % stretch
    ref = np.concatenate([np.zeros(starts), stereo[:, 0] / 32768.0])[:total]
    far_full = np.concatenate([ref, np.zeros(padded)])
    near_full = np.concatenate([stereo[:, 1] / 32768.0, np.zeros(padded)])
    kept = np.empty(len(near_full), dtype=np.float32)

    for pass_idx in range(2):
        far_buf = np.zeros((stretches, bins), np.complex128)
        last = np.zeros(stretch, dtype=np.float64)
        for i in range(0, len(near_full), stretch):
            far = far_full[i : i + stretch]
            mic = near_full[i : i + stretch]
            far_buf[1:] = far_buf[:-1]
            far_buf[0] = np.fft.rfft(np.concatenate([last, far]))
            last = far

            used = mic - np.fft.irfft(np.sum(used_w * far_buf, axis=0))[stretch:]
            missed_used = 0.9 * missed_used + 0.1 * float(np.sum(used**2))
            talking = bool(np.sqrt(np.mean(far**2)) * 32768 >= above)
            energy = np.sum(np.abs(far_buf) ** 2, axis=0) + stretches * floor

            for idx, step in enumerate(steps):
                missed = mic - np.fft.irfft(np.sum(learners_w[idx] * far_buf, axis=0))[stretch:]
                learners_m[idx] = 0.9 * learners_m[idx] + 0.1 * float(np.sum(missed**2))
                if talking:
                    spec = np.fft.rfft(np.concatenate([np.zeros(stretch), missed]))
                    learners_w[idx] = learners_w[idx] + step * np.conj(far_buf) * spec / energy
                    one = blocks % stretches
                    taps = np.fft.irfft(learners_w[idx][one])
                    taps[stretch:] = 0
                    learners_w[idx][one] = np.fft.rfft(taps)
                if learners_m[idx] > 4 * missed_used + 1e-12:
                    learners_w[idx] = used_w.copy()
                    learners_m[idx] = missed_used

            best_idx = 0 if learners_m[0] <= learners_m[1] else 1
            if learners_m[best_idx] < 0.9 * missed_used:
                used_w = learners_w[best_idx].copy()
                missed_used = learners_m[best_idx]
            blocks += 1
            if pass_idx == 1:
                kept[i : i + stretch] = used.astype(np.float32)

    out = stereo.copy()
    out[:, 1] = np.clip(np.rint(kept[:total].astype(np.float64) * 32768.0), -32768, 32767)
    return out


def test_cancel_bleed_and_split_channels_decode_once_without_flac_roundtrip(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stereo, _near, _mask = _synthetic_meeting_arrays(seconds=5.0)
    source = tmp_path / "meeting.flac"
    cleaned = tmp_path / "cleaned.flac"
    split_dir = tmp_path / "split"
    split_dir.mkdir()
    remote_wav = split_dir / "remote.wav"
    mic_wav = split_dir / "mic.wav"
    _write_stereo_flac(source, stereo)

    counts = {"stereo_samples": 0, "av_reads": 0, "av_writes": 0}
    orig_ss = bleed.stereo_samples
    orig_open: Any = av.open

    def counted_ss(src: Path) -> Any:
        counts["stereo_samples"] += 1
        return orig_ss(src)

    def counted_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if mode == "r":
            counts["av_reads"] += 1
        elif mode == "w":
            counts["av_writes"] += 1
        return orig_open(file, mode, *args, **kwargs)

    monkeypatch.setattr(bleed, "stereo_samples", counted_ss)
    monkeypatch.setattr(av, "open", counted_open)

    delay_cb = bleed.cancel_bleed(source, cleaned)
    assert delay_cb == pytest.approx(0.045, abs=0.002)
    assert counts == {"stereo_samples": 1, "av_reads": 1, "av_writes": 1}

    counts["stereo_samples"] = 0
    counts["av_reads"] = 0
    counts["av_writes"] = 0

    delay_sc = local_meeting_stt.split_channels(source, remote_wav, mic_wav)
    assert delay_sc == delay_cb
    assert counts == {"stereo_samples": 1, "av_reads": 1, "av_writes": 0}
    assert not remote_wav.with_name("cleaned.flac").exists()

    # WAV outputs match cleaned FLAC sample-for-sample.
    cleaned_far, cleaned_mic = read(cleaned)
    with wave.open(str(remote_wav), "rb") as wf:
        remote_pcm = array.array("h", wf.readframes(wf.getnframes()))
    with wave.open(str(mic_wav), "rb") as wf:
        mic_pcm = array.array("h", wf.readframes(wf.getnframes()))
    assert remote_pcm == cleaned_far
    assert mic_pcm == cleaned_mic


def test_no_bleed_recording_decodes_once_in_both_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "headphones.flac"
    cleaned = tmp_path / "cleaned.flac"
    remote_wav = tmp_path / "remote.wav"
    mic_wav = tmp_path / "mic.wav"
    write(source, [voice(21, 4), voice(22, 4)], "flac")

    decodes = 0
    orig_ss = bleed.stereo_samples

    def counted_ss(src: Path) -> Any:
        nonlocal decodes
        decodes += 1
        return orig_ss(src)

    monkeypatch.setattr(bleed, "stereo_samples", counted_ss)

    assert bleed.cancel_bleed(source, cleaned) is None
    assert decodes == 1
    assert local_meeting_stt.split_channels(source, remote_wav, mic_wav) is None
    assert decodes == 2
    assert read(cleaned) == read(source)


def test_optimized_canceller_matches_reference_bit_exact_and_quality_metrics(
    tmp_path: Path,
) -> None:
    # Include a non-multiple-of-256 tail to verify partial-block padding parity.
    stereo, near_clean, far_only = _synthetic_meeting_arrays(seconds=6.0, extra_samples=137)
    source = tmp_path / "meeting.flac"
    cleaned = tmp_path / "cleaned.flac"
    _write_stereo_flac(source, stereo)

    delay = bleed.cancel_bleed(source, cleaned)
    assert delay is not None
    assert delay == pytest.approx(0.045, abs=0.002)

    kept_far, kept_mic = read(cleaned)
    actual = np.stack([np.asarray(kept_far, np.int16), np.asarray(kept_mic, np.int16)], axis=1)
    ahead = bleed._AHEAD  # pyright: ignore[reportPrivateUsage] - matches cancel_bleed lead-in
    starts = max(0, round(delay * RATE) - ahead)
    expected = _reference_two_pass_fdaf(stereo, starts)

    assert actual.shape == expected.shape
    assert np.array_equal(actual, expected)

    rms_before = float(np.sqrt(np.mean(stereo[far_only, 1].astype(np.float64) ** 2)))
    rms_after = float(np.sqrt(np.mean(actual[far_only, 1].astype(np.float64) ** 2)))
    bleed_reduction_db = 20.0 * math.log10(rms_before / max(rms_after, 1e-6))
    near_active = np.abs(near_clean) > 50.0
    near_corr = float(
        np.corrcoef(near_clean[near_active], actual[near_active, 1].astype(np.float64))[0, 1]
    )
    assert bleed_reduction_db > 12.0
    assert near_corr > 0.95


def test_disk_spooled_chunked_path_matches_in_memory_bit_exact(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stereo, _near, _mask = _synthetic_meeting_arrays(seconds=5.0, extra_samples=91)
    source = tmp_path / "meeting.flac"
    in_mem_out = tmp_path / "in_mem.flac"
    spooled_out = tmp_path / "spooled.flac"
    _write_stereo_flac(source, stereo)

    delay_mem = bleed.cancel_bleed(source, in_mem_out)

    # Force disk spooling and small streaming chunks across multiple chunk boundaries.
    stretch = bleed._STRETCH  # pyright: ignore[reportPrivateUsage] - align test chunk to block size
    monkeypatch.setattr(bleed, "_SPOOL_FRAMES", 8_192)
    monkeypatch.setattr(bleed, "_READ_FRAMES", 4_096)
    monkeypatch.setattr(bleed, "_CHUNK_FRAMES", 32 * stretch)

    delay_spool = bleed.cancel_bleed(source, spooled_out)
    assert delay_spool == delay_mem
    assert read(spooled_out) == read(in_mem_out)


def test_canceller_stretch_matches_batched_process_blocks_bit_exact() -> None:
    stereo, _near, _mask = _synthetic_meeting_arrays(seconds=2.5)
    stretch = bleed._STRETCH  # pyright: ignore[reportPrivateUsage] - exercise exact block sizing
    n_blocks = len(stereo) // stretch
    far_blocks = (stereo[: n_blocks * stretch, 0] / 32768.0).reshape(n_blocks, stretch)
    near_blocks = (stereo[: n_blocks * stretch, 1] / 32768.0).reshape(n_blocks, stretch)

    c_batch = bleed._Canceller()  # pyright: ignore[reportPrivateUsage] - direct unit parity check
    c_single = bleed._Canceller()  # pyright: ignore[reportPrivateUsage] - direct unit parity check

    out_batch = c_batch.process_blocks(far_blocks, near_blocks)
    out_single = np.stack(
        [c_single.stretch(far_blocks[i], near_blocks[i]) for i in range(n_blocks)]
    )
    assert np.array_equal(out_batch, out_single)


def test_empty_stereo_recording_handled_cleanly(tmp_path: Path) -> None:
    source = tmp_path / "empty.wav"
    cleaned = tmp_path / "cleaned.flac"
    remote_wav = tmp_path / "remote.wav"
    mic_wav = tmp_path / "mic.wav"
    with wave.open(str(source), "wb") as wf:
        wf.setparams((2, 2, RATE, 0, "NONE", "not compressed"))
        wf.writeframes(b"")

    assert bleed.cancel_bleed(source, cleaned) is None
    assert local_meeting_stt.split_channels(source, remote_wav, mic_wav) is None
    with wave.open(str(remote_wav), "rb") as wf:
        assert wf.getnframes() == 0
    with wave.open(str(mic_wav), "rb") as wf:
        assert wf.getnframes() == 0
