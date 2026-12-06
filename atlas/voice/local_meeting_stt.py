"""Transcribe a recording with local Parakeet and Nemotron models: a meeting's, kept with its
two channels (`ParakeetMeetings`), or one the user sent in chat, an audio file or a video's
sound (`ParakeetFiles`). Both cut it into the same windows and tell voices apart the same way."""

import asyncio
import logging
import string
import tempfile
import time
import wave
from collections.abc import AsyncIterable, Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass
from itertools import chain
from pathlib import Path

from pydantic import BaseModel, Field

from atlas.integrations.deepgram import UNREADABLE, ListenFailed, Transcript, transcript_of
from atlas.listened import Listened, log_listened
from atlas.local_models import (
    ENGINE,
    Installed,
    LocalModels,
    LocalModelsUnavailable,
    ModelState,
    on_disk,
)
from atlas.speech_models import SPEAKER_LABELS, LocalModel
from atlas.voice.bleed import RATE, cancel_bleed, stereo_samples
from atlas.voice.meeting_stt import (
    Json,
    MeetingTranscript,
    assign_speakers,
    room_audio,
    turns_from_words,
)

logger = logging.getLogger(__name__)

# Parakeet attends to the whole window; the overlap gives boundary words context.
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
    """A meeting heard by `model`, with `SPEAKER_LABELS` for who spoke; `installed` gives both,
    downloading what is missing."""

    def __init__(self, model: LocalModel, installed: Callable[[], Awaitable[Installed]]) -> None:
        self._model = model
        self._installed = installed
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
            installed = await self._installed()
            with tempfile.TemporaryDirectory(prefix="atlas-meeting-") as temporary:
                return await _hear(installed, self._model, Path(temporary), audio, speakers, asides)


class _NoSound(Exception):
    """The file has no sound track: a silent video."""


class _Unreadable(Exception):
    """av couldn't read the file as a recording or a video."""


@dataclass
class _Going:
    """How hearing one sent file is going, for its line: the step it is on, then how it ended."""

    closed: str = "not ready"
    seconds: float | None = None
    bytes: int = 0
    words: int = 0
    failed: bool = True


class ParakeetFiles:
    """A recording or video the user sent in chat, heard by `model` once it is on disk, with
    `SPEAKER_LABELS` telling its voices apart when they are there or download now; `models`
    follows the downloads (the engine's own, `local_models.ENGINE`, unless a test gives
    another). One file at a time, as a run takes the computer's cores. Each file leaves one line
    (`log_listened`)."""

    def __init__(self, model: LocalModel, models: LocalModels = ENGINE) -> None:
        self._model = model
        self._models = models
        self._slot = asyncio.Lock()

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        """Its turns, each voice "Speaker 1", "Speaker 2" in the order they first speak, and how
        long it runs. Any kind av reads, so `media_type` is only the caller's. Raises
        ListenFailed with why, in words for the model."""
        began = time.monotonic()  # real clock: measures how long the listening took
        going = _Going()
        try:
            async with self._slot:
                installed = await self._ready(going)
                with tempfile.TemporaryDirectory(prefix="atlas-file-") as folder:
                    transcript = await self._hear(installed, audio, Path(folder), going)
            going.failed = False
            return transcript
        except _NoSound:
            going.closed = "no sound"
            raise ListenFailed(_NO_SOUND) from None
        except _Unreadable as unreadable:
            going.closed = f"unreadable ({unreadable})"
            raise ListenFailed(UNREADABLE) from None
        except (OSError, RuntimeError, ValueError) as error:
            going.closed = f"error {type(error).__name__} while {going.closed}"
            raise ListenFailed(_NOT_READY["installed"]) from None
        except asyncio.CancelledError:
            going.closed = f"cancelled while {going.closed}"
            raise
        finally:
            log_listened(
                Listened(
                    "Parakeet",
                    "file",
                    about,
                    going.seconds,
                    going.bytes,
                    time.monotonic() - began,  # real clock: measures how long the listening took
                    going.closed,
                    going.failed,
                    going.words,
                )
            )

    async def _ready(self, going: _Going) -> Installed:
        """The runtime and the model, with the speaker labels when they are there or download
        now. Raises ListenFailed while the model itself isn't on disk, asking for it."""
        installed = on_disk(self._model)
        if installed is None:
            state = self._models.state(self._model)
            if state in ("missing", "failed"):
                self._models.want(self._model)
            going.closed = f"not ready: model {state}"
            raise ListenFailed(_NOT_READY[state])
        going.closed = "downloading the speaker labels"
        with suppress(LocalModelsUnavailable):
            return await self._models.fetch(self._model, SPEAKER_LABELS)
        return installed

    async def _hear(
        self, installed: Installed, audio: AsyncIterable[bytes], folder: Path, going: _Going
    ) -> Transcript:
        sent, sound, inputs, output = (folder / name for name in ("sent", "sound.wav", "in", "out"))
        going.closed = "receiving"
        going.bytes = await _kept(audio, sent)
        going.closed = "decoding"
        going.seconds = await _in_thread(lambda: _mono(sent, sound))
        inputs.mkdir()
        windows = await _in_thread(lambda: _windows(sound, 0, inputs))
        words: list[Json] = []
        if windows:
            going.closed = "hearing"
            output.mkdir()
            await installed.run(
                "transcribe",
                str(inputs),
                "--model",
                str(installed.weights(self._model)),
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
            words, _ = await asyncio.to_thread(_words, output, windows)
        if words and on_disk(SPEAKER_LABELS) is not None:
            going.closed = "telling voices apart"
            assign_speakers(words, await _diarize(installed, sound))
        _fill_speakers(words)
        going.closed = f"finished after {len(windows)} window{'' if len(windows) == 1 else 's'}"
        going.words = len(words)
        return await asyncio.to_thread(transcript_of, words, going.seconds)


_NO_SOUND = "This file has no sound, so there is nothing to listen to."
_TRY_LATER = (
    "Atlas is still downloading its speech model, so it can't listen to this recording yet."
    " Tell the user, and read it again in a minute or two."
)
# What the model is told of a file heard while the speech model is in each state.
_NOT_READY: dict[ModelState, str] = {
    "missing": _TRY_LATER,
    "downloading": _TRY_LATER,
    "failed": (
        "Atlas's speech model didn't download, so it can't listen to this recording yet. It is"
        " trying again: read it again in a few minutes."
    ),
    "unsupported": (
        "Atlas can't listen to audio on this engine's computer: its speech model runs on a Mac or"
        " a Linux engine."
    ),
    "installed": "Atlas's speech model couldn't hear this recording. Try again soon.",
}


async def _kept(audio: AsyncIterable[bytes], path: Path) -> int:
    """`audio` written to `path` as it arrives, never held whole; how many bytes it was."""
    size = 0
    with path.open("wb") as file:
        async for chunk in audio:
            await asyncio.to_thread(file.write, chunk)
            size += len(chunk)
    return size


def _mono(source: Path, target: Path) -> float:
    """`source`'s first sound track, whatever kind of file holds it, as a 16 kHz mono WAV at
    `target`; how many seconds it runs. Raises _NoSound for a file with none, and _Unreadable for
    one av can't read."""
    # Only once a file is heard: loading av's FFmpeg libraries slows the engine's start.
    import av
    import av.error

    try:
        with av.open(str(source)) as recording:
            if not recording.streams.audio:
                raise _NoSound
            resampler = av.AudioResampler(format="s16", layout="mono", rate=RATE)
            frames = 0
            with wave.open(str(target), "wb") as written:
                written.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                for frame in chain(recording.decode(recording.streams.audio[0]), [None]):
                    for part in resampler.resample(frame):
                        written.writeframesraw(bytes(part.planes[0])[: part.samples * 2])
                        frames += part.samples
    except av.error.FFmpegError as error:
        raise _Unreadable(type(error).__name__) from error
    return frames / RATE


def _fill_speakers(words: list[Json]) -> None:
    """Gives a word whose speaker the labels left unsure the speaker of the word before it, or of
    the first labelled word at the start; speaker 0 when none is labelled."""
    labelled = [word["speaker"] for word in words if "speaker" in word]
    last = labelled[0] if labelled else 0
    for word in words:
        last = word.setdefault("speaker", last)


async def _in_thread[T](work: Callable[[], T]) -> T:
    """`work` off the event loop. Cancelled, it still waits for the worker, which may be writing
    into a temporary directory its caller is about to delete."""
    running = asyncio.get_running_loop().run_in_executor(None, work)
    try:
        return await asyncio.shield(running)
    except asyncio.CancelledError:
        with suppress(Exception):
            await running
        raise


async def _hear(
    installed: Installed,
    model: LocalModel,
    folder: Path,
    audio: Path,
    speakers: list[Json],
    asides: list[Json],
) -> MeetingTranscript:
    remote, mic = folder / "remote.wav", folder / "mic.wav"
    inputs = folder / "windows"
    inputs.mkdir()
    late, windows = await _prepare(audio, remote, mic, inputs)
    if not windows:
        return MeetingTranscript([], speaker_bleed=late is not None)
    output = folder / "words"
    output.mkdir()
    await installed.run(
        "transcribe",
        str(inputs),
        "--model",
        str(installed.weights(model)),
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
        speakers = await _diarize(installed, remote)
    if len(mic_words) >= 40 and room_audio(len(far_words), len(mic_words)):
        assign_speakers(mic_words, await _diarize(installed, mic))
    turns = await asyncio.to_thread(turns_from_words, far_words + mic_words, speakers, asides)
    return MeetingTranscript(turns, speaker_bleed=late is not None)


async def _prepare(
    audio: Path, remote: Path, mic: Path, inputs: Path
) -> tuple[float | None, list[_Window]]:
    return await _in_thread(lambda: _channels(audio, remote, mic, inputs))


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


async def _diarize(installed: Installed, track: Path) -> list[Json]:
    output = track.with_suffix(".json")
    try:
        await installed.run(
            "diarize",
            str(track),
            "--model",
            str(installed.weights(SPEAKER_LABELS)),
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
