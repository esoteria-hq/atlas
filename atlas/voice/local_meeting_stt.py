"""Transcribe a retained recording with local Parakeet and Nemotron models."""

import asyncio
import logging
import string
import tempfile
import wave
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from atlas import paths
from atlas.voice.bleed import RATE, cancel_bleed, stereo_samples
from atlas.voice.meeting_model import MeetingModel, meeting_model
from atlas.voice.meeting_stt import (
    Json,
    MeetingTranscript,
    assign_speakers,
    room_audio,
    turns_from_words,
)

logger = logging.getLogger(__name__)

# Parakeet attends to the whole window. The overlap gives boundary words context without
# increasing the model's memory with the length of the meeting.
_WINDOW = 90 * RATE
_OVERLAP = 2 * RATE


@dataclass(frozen=True)
class _Window:
    file: Path
    channel: int
    offset: int
    start: int
    end: int


class _Word(BaseModel):
    word: str
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(ge=0, allow_inf_nan=False)


class _Heard(BaseModel):
    words: list[_Word]


class _Speaker(BaseModel):
    start: float = Field(ge=0, allow_inf_nan=False)
    end: float = Field(ge=0, allow_inf_nan=False)
    speaker: int = Field(ge=1)


class _Diarized(BaseModel):
    segments: list[_Speaker]


class ParakeetMeetings:
    def __init__(self, model: Callable[[], Awaitable[MeetingModel]] = meeting_model) -> None:
        self._model = model
        self._slot = asyncio.Lock()

    async def transcribe(
        self,
        audio: Path,
        speakers: list[Json],
        asides: list[Json],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        async with self._slot:
            model = await self._model()
            with tempfile.TemporaryDirectory(prefix="atlas-meeting-") as temporary:
                return await _hear(model, Path(temporary), audio, speakers, asides)


async def _hear(
    model: MeetingModel, folder: Path, audio: Path, speakers: list[Json], asides: list[Json]
) -> MeetingTranscript:
    remote, mic = folder / "remote.wav", folder / "mic.wav"
    inputs = folder / "windows"
    inputs.mkdir()
    late, windows = await _prepare(audio, remote, mic, inputs)
    if not windows:
        return MeetingTranscript([], speaker_bleed=late is not None)
    output = folder / "words"
    output.mkdir()
    await _run(
        model.executable,
        "transcribe",
        str(inputs),
        "--model",
        str(model.parakeet),
        "--device",
        "cpu",
        "--word-times",
        "--format",
        "json",
        "--output-dir",
        str(output),
        "--concurrency",
        "1",
    )
    far_words, mic_words = await asyncio.to_thread(_words, output, windows)
    if far_words and not speakers:
        speakers = await _diarize(model, remote)
    if len(mic_words) >= 40 and room_audio(len(far_words), len(mic_words)):
        assign_speakers(mic_words, await _diarize(model, mic))
    turns = await asyncio.to_thread(turns_from_words, far_words + mic_words, speakers, asides)
    return MeetingTranscript(turns, speaker_bleed=late is not None)


async def _prepare(
    audio: Path, remote: Path, mic: Path, inputs: Path
) -> tuple[float | None, list[_Window]]:
    work = asyncio.get_running_loop().run_in_executor(None, _channels, audio, remote, mic, inputs)
    try:
        return await asyncio.shield(work)
    except asyncio.CancelledError:
        # The worker may still be writing into the temporary recording directory.
        with suppress(Exception):
            await work
        raise


def _channels(
    audio: Path, remote: Path, mic: Path, inputs: Path
) -> tuple[float | None, list[_Window]]:
    cleaned = remote.with_name("cleaned.flac")
    late = cancel_bleed(audio, cleaned)
    with wave.open(str(remote), "wb") as far_file, wave.open(str(mic), "wb") as mic_file:
        for track in (far_file, mic_file):
            track.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        for samples in stereo_samples(cleaned):
            far_file.writeframesraw(samples[:, 0].tobytes())
            mic_file.writeframesraw(samples[:, 1].tobytes())
    cleaned.unlink()
    return late, [*_windows(remote, 0, inputs), *_windows(mic, 1, inputs)]


def _windows(track: Path, channel: int, inputs: Path) -> list[_Window]:
    windows: list[_Window] = []
    with wave.open(str(track), "rb") as source:
        frames = source.getnframes()
        for index, start in enumerate(range(0, frames, _WINDOW)):
            offset = max(0, start - _OVERLAP)
            end = min(start + _WINDOW, frames)
            source.setpos(offset)
            payload = source.readframes(min(end + _OVERLAP, frames) - offset)
            path = inputs / f"{track.stem}-{index}.wav"
            with wave.open(str(path), "wb") as window:
                window.setparams(source.getparams())
                window.writeframes(payload)
            windows.append(_Window(path, channel, offset, start, end))
    return windows


def _words(output: Path, windows: list[_Window]) -> tuple[list[Json], list[Json]]:
    channels: tuple[list[Json], list[Json]] = ([], [])
    for window in windows:
        heard = _Heard.model_validate_json((output / f"{window.file.stem}.json").read_bytes())
        for word in heard.words:
            start = word.start + window.offset / RATE
            end = word.end + window.offset / RATE
            middle = (start + end) / 2
            if window.start / RATE <= middle < window.end / RATE and start <= end:
                channels[window.channel].append(
                    {
                        "channel": window.channel,
                        "start": start,
                        "end": end,
                        "word": word.word.strip(string.punctuation).casefold(),
                        "punctuated_word": word.word,
                    }
                )
    return channels


async def _diarize(model: MeetingModel, track: Path) -> list[Json]:
    output = track.with_suffix(".json")
    try:
        await _run(
            model.executable,
            "diarize",
            str(track),
            "--model",
            str(model.diarizer),
            "--device",
            "cpu",
            "--preset",
            "v3-streaming",
            "--format",
            "json",
            "--output",
            str(output),
        )
        heard = _Diarized.model_validate_json(output.read_bytes())
    except (OSError, ValueError, RuntimeError) as error:
        logger.warning("Local speaker labeling failed (%s)", type(error).__name__)
        return []
    return [
        {"start": part.start, "end": part.end, "speaker": part.speaker - 1}
        for part in heard.segments
        if part.end > part.start
    ]


async def _run(executable: Path, *args: str) -> None:
    process = await asyncio.create_subprocess_exec(
        str(executable),
        *args,
        env=paths.program_environment(),
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        status = await process.wait()
    except asyncio.CancelledError:
        with suppress(ProcessLookupError):
            process.kill()
        await process.wait()
        raise
    if status:
        raise RuntimeError(f"Local meeting {args[0]} exited with status {status}")
