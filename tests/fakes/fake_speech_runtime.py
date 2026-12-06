"""A stand-in for the pinned NeMo-Speech.cpp runtime hearing whole recordings, and recordings to
send it. `transcribe <folder> ... --word-times --format json --output-dir <out>` hears each
16 kHz mono WAV in the folder: a word of `SENTENCE` for each second of it with sound in it, the
second's place in the WAV choosing the word. `diarize <wav> ... --output <json>` says speaker 1
spoke until `SPEAKER_TWO_FROM` seconds and speaker 2 after."""

import io
import sys
from pathlib import Path
from typing import Any

import numpy as np

SENTENCE = ["Hi", "Sarah,", "the", "pilot", "starts", "on", "Monday."]
SPEAKER_TWO_FROM = 50.0

RUNTIME = f"""#!{sys.executable}
import array
import json
import sys
import wave
from pathlib import Path

SENTENCE = {SENTENCE!r}
operation, source, *options = sys.argv[1:]
if operation == "diarize":
    Path(options[options.index("--output") + 1]).write_text(json.dumps({{"segments": [
        {{"start": 0.0, "end": {SPEAKER_TWO_FROM}, "speaker": 1}},
        {{"start": {SPEAKER_TWO_FROM}, "end": 100000.0, "speaker": 2}},
    ]}}))
    sys.exit(0)
assert operation == "transcribe" and "--word-times" in options
output = Path(options[options.index("--output-dir") + 1])
for window in Path(source).glob("*.wav"):
    with wave.open(str(window)) as audio:
        assert (audio.getnchannels(), audio.getframerate(), audio.getsampwidth()) == (1, 16000, 2)
        frames = audio.readframes(audio.getnframes())
    words = []
    for second in range(len(frames) // 32000):
        heard = array.array("h", frames[second * 32000 : (second + 1) * 32000])
        if max(map(abs, heard)) > 1000:
            word = SENTENCE[second % len(SENTENCE)]
            words.append({{"word": word, "start": second + 0.1, "end": second + 0.5}})
    (output / (window.stem + ".json")).write_text(json.dumps({{"words": words}}))
"""


def install(executable: Path) -> None:
    executable.parent.mkdir(parents=True, exist_ok=True)
    executable.write_text(RUNTIME)
    executable.chmod(0o700)


def tone(seconds: float, rate: int, loud: list[tuple[float, float]]) -> np.ndarray:
    """`seconds` of mono float audio at `rate`: a 440 Hz tone over each (start, end) of `loud`,
    silence elsewhere."""
    times = np.arange(int(seconds * rate)) / rate
    sound = np.zeros_like(times, dtype=np.float32)
    for start, end in loud:
        within = (times >= start) & (times < end)
        sound[within] = 0.3 * np.sin(2 * np.pi * 440 * times[within])
    return sound


def recording(
    container: str,
    sound: np.ndarray | None,
    *,
    codec: str = "aac",
    rate: int = 48_000,
    video: str | None = None,
    pictures: float | None = None,
) -> bytes:
    """`sound` in `codec` at `rate` in `container` ("ipod" writes an M4A), with dark pictures in
    `video`'s codec beside it, as long as the sound or `pictures` seconds; no sound track at all
    when `sound` is None."""
    import av

    written = io.BytesIO()
    # av's stubs leave its packets' type open; these files are only written here.
    out: Any = av.open(written, "w", format=container)
    film: Any = None
    with out:
        if video:
            film = out.add_stream(video, rate=10)
            film.width, film.height, film.pix_fmt = 64, 64, "yuv420p"
        if sound is not None:
            audio: Any = out.add_stream(codec, rate=rate, layout="mono")
            # Windows Media's encoder opens only at a low bit rate for one channel.
            audio.bit_rate = 32_000
            # The encoder converts the float frames to its own format and frame size.
            for start in range(0, len(sound), 1024):
                frame = av.AudioFrame.from_ndarray(
                    sound[None, start : start + 1024], format="fltp", layout="mono"
                )
                frame.sample_rate, frame.pts = rate, start
                for packet in audio.encode(frame):
                    out.mux(packet)
            for packet in audio.encode():
                out.mux(packet)
        if video:
            seconds = (
                pictures if pictures is not None else len(sound if sound is not None else []) / rate
            )
            for index in range(int(seconds * 10)):
                picture = av.VideoFrame.from_ndarray(
                    np.zeros((64, 64, 3), np.uint8), format="rgb24"
                )
                picture.pts = index
                for packet in film.encode(picture):
                    out.mux(packet)
            for packet in film.encode():
                out.mux(packet)
    return written.getvalue()
