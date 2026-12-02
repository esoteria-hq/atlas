"""Meeting recordings made and measured in tests: speech-like sound, written and read through av."""

import array
import math
import random
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import av

RATE = 16_000


def voice(seed: int, seconds: float) -> array.array[int]:
    """Noise shaped like speech: syllable-length bursts that rise and fall."""
    rng = random.Random(seed)
    return array.array(
        "h",
        (
            int(rng.gauss(0, 3000) * abs(math.sin(math.pi * i / (RATE * 0.25))))
            for i in range(int(RATE * seconds))
        ),
    )


def bled(far: array.array[int], seconds_late: float, gain: float) -> array.array[int]:
    """The far end as the laptop's speakers put it back into the mic."""
    late = int(RATE * seconds_late)
    mic = array.array("h", [0] * len(far))
    for i, s in enumerate(far[: len(far) - late]):
        mic[i + late] = int(s * gain)
    return mic


def write(path: Path, channels: Sequence[array.array[int]], codec: str) -> None:
    """One channel is mono, two are stereo (system first, as a recording has them)."""
    layout = "stereo" if len(channels) == 2 else "mono"
    with av.open(str(path), "w") as written:
        # av's stubs leave its encoders' packets untyped.
        out: Any = written
        stream: Any = out.add_stream(codec, rate=RATE, layout=layout)
        interleaved = array.array("h", (s for frame in zip(*channels, strict=True) for s in frame))
        frame = av.AudioFrame(format="s16", layout=layout, samples=len(channels[0]))
        frame.sample_rate = RATE
        frame.planes[0].update(interleaved.tobytes())
        for packet in [*stream.encode(frame), *stream.encode(None)]:
            out.mux(packet)


def read(path: Path) -> tuple[array.array[int], array.array[int]]:
    samples = array.array("h")
    with av.open(str(path)) as source:
        resampler = av.AudioResampler(format="s16", layout="stereo", rate=RATE)
        for frame in source.decode(audio=0):
            for out in resampler.resample(frame):
                samples.frombytes(bytes(out.planes[0])[: out.samples * 4])
    return samples[0::2], samples[1::2]


def level(samples: array.array[int]) -> float:
    return 10 * math.log10(sum(s * s for s in samples) / len(samples) + 1e-9)
