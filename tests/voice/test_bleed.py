"""The far end's voice leaves a meeting's microphone channel, however late the speakers play it
back; the user's own voice stays, even while the far end talks over it; a mic with no bleed and the
system channel stay as they were."""

import array
import subprocess
import sys
from pathlib import Path
from typing import Any

import av
import numpy as np
import pytest

from atlas.voice.bleed import (
    _Canceller,  # pyright: ignore[reportPrivateUsage] - the test feeds the subtraction pieces alone
    _subtracted,  # pyright: ignore[reportPrivateUsage] - the test feeds the subtraction pieces alone
    cancel_bleed,
)
from tests.voice.audio import RATE, bled, level, read, voice, write


def in_a_room(far: array.array[int], seconds_late: float, gain: float) -> array.array[int]:
    """The far end as a laptop in a small room puts it back into the mic: its reflections off the
    walls (decaying over about 0.35 s) and the speakers' distortion, `seconds_late`."""
    rng = np.random.default_rng(0)
    t = np.arange(int(0.3 * RATE)) / RATE
    walls = rng.normal(0, 1, t.size) * np.exp(-6.9 * t / 0.35)
    walls[0] = 4.0
    walls /= np.sqrt(np.sum(walls**2))
    played = np.tanh(2 * np.convolve(np.asarray(far) / 32768, walls)[: len(far)]) / 2
    late = int(RATE * seconds_late)
    heard = np.concatenate([np.zeros(late), played[: len(far) - late]]) * 32768 * gain
    return array.array("h", heard.astype(np.int16).tobytes())


def mixed(*parts: array.array[int]) -> array.array[int]:
    return array.array("h", (max(-32768, min(32767, sum(s))) for s in zip(*parts, strict=True)))


# A meeting comes as 48 kbps AAC, whose own noise on both channels is more than any subtraction can
# take out: measured, the same bleed falls 35 dB from a lossless recording and 13.5 dB from AAC.
FORMATS = pytest.mark.parametrize(("codec", "falls"), [("flac", 25), ("aac", 10)])


@FORMATS
def test_the_far_end_heard_on_the_speakers_leaves_the_mic_and_the_user_stays(
    tmp_path: Path, codec: str, falls: float
) -> None:
    far_talk, user_talk = voice(1, 6), voice(2, 3)
    far = array.array("h", [*far_talk, *[0] * len(user_talk)])
    mic = bled(far, 0.06, 0.4)
    mic[len(far_talk) :] = user_talk
    source, cleaned = tmp_path / f"take.{codec}", tmp_path / "cleaned.flac"
    write(source, [far, mic], codec)
    heard_far, heard_mic = read(source)

    late = cancel_bleed(source, cleaned)

    kept_far, kept_mic = read(cleaned)
    bled_alone = slice(2 * RATE, len(far_talk))  # past the canceller's first seconds of learning
    user = slice(len(far_talk), len(far))
    assert late == pytest.approx(0.06, abs=0.002)
    assert len(kept_mic) == len(heard_mic)
    assert level(kept_mic[bled_alone]) < level(heard_mic[bled_alone]) - falls
    assert abs(level(kept_mic[user]) - level(heard_mic[user])) < 3
    assert kept_far == heard_far


def test_the_user_keeps_talking_while_the_far_end_talks_over_them(tmp_path: Path) -> None:
    far_talk, user_talk = voice(4, 10), voice(5, 4)
    both = slice(6 * RATE, 10 * RATE)
    user = array.array("h", [0] * len(far_talk))
    user[both] = user_talk
    source, cleaned = tmp_path / "take.m4a", tmp_path / "take.flac"
    write(source, [far_talk, mixed(user, in_a_room(far_talk, 0.04, 0.8))], "aac")
    write(tmp_path / "alone.m4a", [far_talk, user], "aac")
    _, user_heard_alone = read(tmp_path / "alone.m4a")

    cancel_bleed(source, cleaned)

    _, kept_mic = read(cleaned)
    assert abs(level(kept_mic[both]) - level(user_heard_alone[both])) < 3


def test_the_far_end_starting_after_a_silence_never_makes_the_mic_worse(tmp_path: Path) -> None:
    # The far end talks two seconds in four; the user talks all the while, louder than the bleed.
    far_talk = voice(9, 16)
    for start in range(2 * RATE, len(far_talk), 4 * RATE):
        far_talk[start : start + 2 * RATE] = array.array("h", [0] * (2 * RATE))
    user = voice(10, 16)
    source, cleaned = tmp_path / "take.m4a", tmp_path / "take.flac"
    write(source, [far_talk, mixed(user, in_a_room(far_talk, 0.04, 0.5))], "aac")
    write(tmp_path / "alone.m4a", [far_talk, user], "aac")
    _, user_heard_alone = read(tmp_path / "alone.m4a")
    _, heard_mic = read(source)

    cancel_bleed(source, cleaned)

    _, kept_mic = read(cleaned)
    for start in range(4 * RATE, len(far_talk), 4 * RATE):
        talking = slice(start, start + 2 * RATE)
        bleed_in = level(minus(heard_mic[talking], user_heard_alone[talking]))
        bleed_left = level(minus(kept_mic[talking], user_heard_alone[talking]))
        assert bleed_left < bleed_in, (
            f"{start / RATE:.0f} s: bleed {bleed_in:.1f} dB, {bleed_left:.1f} dB left"
        )


def minus(a: array.array[int], b: array.array[int]) -> array.array[int]:
    return array.array("h", (max(-32768, min(32767, x - y)) for x, y in zip(a, b, strict=True)))


@FORMATS
def test_bleed_a_bluetooth_speaker_plays_late_still_leaves_the_mic(
    tmp_path: Path, codec: str, falls: float
) -> None:
    far_talk = voice(6, 8)
    source, cleaned = tmp_path / f"take.{codec}", tmp_path / "cleaned.flac"
    write(source, [far_talk, bled(far_talk, 0.3, 0.4)], codec)
    _, heard_mic = read(source)

    late = cancel_bleed(source, cleaned)

    _, kept_mic = read(cleaned)
    bled_alone = slice(3 * RATE, len(far_talk))
    assert late == pytest.approx(0.3, abs=0.002)
    assert level(kept_mic[bled_alone]) < level(heard_mic[bled_alone]) - falls


@pytest.mark.parametrize("samples_late", [960.25, 960.5])
def test_bleed_arriving_between_two_samples_leaves_the_mic(
    tmp_path: Path, samples_late: float
) -> None:
    # A real speaker's sound reaches the mic between two samples, never exactly on one. Measured
    # on this lossless take: 28 and 25 dB removed, against 14 and 18 with the filter starting on
    # the delay found.
    far_talk = voice(6, 8)
    source, cleaned = tmp_path / "take.flac", tmp_path / "cleaned.flac"
    write(source, [far_talk, played_late(far_talk, samples_late, 0.4)], "flac")
    _, heard_mic = read(source)

    cancel_bleed(source, cleaned)

    _, kept_mic = read(cleaned)
    bled_alone = slice(3 * RATE, len(far_talk))
    assert level(kept_mic[bled_alone]) < level(heard_mic[bled_alone]) - 22


def played_late(far: array.array[int], samples_late: float, gain: float) -> array.array[int]:
    """The far end `samples_late` later, a fraction of a sample included, as the mic hears it."""
    n = 2 * len(far)
    spectrum = np.fft.rfft(np.asarray(far, float), n)
    shift = np.exp(-2j * np.pi * np.arange(spectrum.size) * samples_late / n)
    heard = np.fft.irfft(spectrum * shift, n)[: len(far)] * gain
    return array.array("h", np.clip(np.rint(heard), -32768, 32767).astype(np.int16).tobytes())


def test_a_mic_that_hears_no_bleed_is_kept_as_recorded(tmp_path: Path) -> None:
    source, cleaned = tmp_path / "take.m4a", tmp_path / "take.flac"
    write(source, [voice(7, 8), voice(8, 8)], "aac")
    heard_far, heard_mic = read(source)

    late = cancel_bleed(source, cleaned)

    assert late is None
    assert read(cleaned) == (heard_far, heard_mic)


# The peak is read from Linux's /proc: getrusage's peak in a child starts at its parent's, pytest's.
@pytest.mark.skipif(sys.platform != "linux", reason="reads the peak from Linux's /proc")
def test_a_long_recording_is_cleaned_a_piece_at_a_time(tmp_path: Path) -> None:
    # Held whole, a recording costs about 15 MB a minute at 48 kHz: five minutes add 75 MB, a nine
    # hour one runs the server out of memory. The filter's own arithmetic is left out (about 100 s
    # an hour) so that five minutes take seconds; what is measured is reading the
    # recording, finding the delay and writing the cleaned one around it.
    source, cleaned = tmp_path / "long.flac", tmp_path / "cleaned.flac"
    write_in_pieces(source, minutes=5, rate=48_000)
    measure = f"""
from pathlib import Path
import numpy as np
from atlas.voice import bleed
def peak_mb():
    status = Path("/proc/self/status").read_text().splitlines()
    return next(int(line.split()[1]) for line in status if line.startswith("VmHWM")) / 1024
bleed._Canceller.stretch = lambda self, far, mic: mic.astype(np.float32)
before = peak_mb()
late = bleed.cancel_bleed(Path({str(source)!r}), Path({str(cleaned)!r}))
print(late, peak_mb() - before)
"""
    root = Path(__file__).parents[2]
    ran = subprocess.run(
        [sys.executable, "-c", measure], cwd=root, capture_output=True, text=True, check=True
    )

    late, grew_mb = ran.stdout.split()
    assert float(late) == pytest.approx(0.06, abs=0.002)
    assert float(grew_mb) < 40, f"cleaning five minutes took {float(grew_mb):.0f} MB more"


def write_in_pieces(path: Path, minutes: int, rate: int) -> None:
    """A stereo FLAC of noise on the system channel and its bleed 60 ms late on the mic, written a
    second at a time so the test itself never holds it whole."""
    rng = np.random.default_rng(0)
    late = int(0.06 * rate)
    still_to_play = np.zeros(late)
    with av.open(str(path), "w") as written:
        # av's stubs leave its encoders' packets untyped.
        out: Any = written
        stream: Any = out.add_stream("flac", rate=rate, layout="stereo")
        for _ in range(minutes * 60):
            far = rng.normal(0, 3000, rate)
            playing = np.concatenate([still_to_play, far])
            still_to_play = playing[rate:]
            stereo = np.stack([far, 0.4 * playing[:rate]], axis=1).astype(np.int16)
            frame = av.AudioFrame.from_ndarray(stereo.reshape(1, -1), format="s16", layout="stereo")
            frame.sample_rate = rate
            for packet in stream.encode(frame):
                out.mux(packet)
        for packet in stream.encode(None):
            out.mux(packet)


def test_an_empty_piece_of_a_recording_changes_nothing() -> None:
    # A decoder may hand over a piece with no samples; the system channel must stay in step.
    far = np.asarray(voice(11, 3), np.int16)
    stereo = np.stack([far, np.asarray(bled(array.array("h", far), 0.06, 0.4))], axis=1)
    pieces = [stereo[i : i + 1000] for i in range(0, len(stereo), 1000)]
    with_an_empty_one = [*pieces[:5], stereo[:0], *pieces[5:]]

    cleaned = np.concatenate(list(_subtracted(iter(pieces), 960, _Canceller())))
    also_cleaned = np.concatenate(list(_subtracted(iter(with_an_empty_one), 960, _Canceller())))

    assert np.array_equal(also_cleaned, cleaned)


def test_a_recording_without_a_system_channel_is_refused(tmp_path: Path) -> None:
    source = tmp_path / "mono.flac"
    write(source, [voice(3, 1)], "flac")

    with pytest.raises(ValueError, match="stereo"):
        cancel_bleed(source, tmp_path / "out.flac")
