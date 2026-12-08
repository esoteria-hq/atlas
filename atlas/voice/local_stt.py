"""SpeechToText on this computer: the chosen local model run through the pinned runtime, so the
user's speech never leaves it, hearing only the voice the voice detector finds in the take. Each
take, opened or not, leaves one line (`listened.log_listened`)."""

import asyncio
import logging
import tempfile
import time
import wave
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import numpy as np

from atlas.listened import Listened, Listening, log_listened
from atlas.local_models import Installed, LocalModels, on_disk
from atlas.speech_models import VOICE_DETECTOR, LocalModel
from atlas.voice import voice_detector
from atlas.voice.stt import (
    FINISH_WITHIN,
    OnChecked,
    OnPartial,
    SpeechToTextBroken,
    SpeechToTextDownloadFailed,
    SpeechToTextPreparing,
    SpeechToTextUnavailable,
    SpeechToTextUnsupported,
    spoken,
)

logger = logging.getLogger(__name__)

A_SECOND = 32_000
LOOK_EVERY = A_SECOND
# Each look hears from this far before where the last one ended: a word cut there is heard whole.
LOOK_BACK = A_SECOND
PART = 20 * A_SECOND
# Looks go on until the first part is heard: a tapped press waits 12 s after its tone for words.
LOOK_UNTIL = PART
PAUSE_WITHIN = 4 * A_SECOND
_FRAME = A_SECOND // 20
# Quieter than -60 dBFS for over a second holds no word. Handed such quiet after words in one run,
# the model makes words up ("Please, you can see that we'll see."), so it hears it as a pause.
_QUIET = 32
_LONGEST_QUIET = A_SECOND
_PAUSE = A_SECOND // 2


class LocalStt:
    def __init__(
        self, model: LocalModel, models: LocalModels, clock: Callable[[], datetime]
    ) -> None:
        self._models = models
        self._model = model
        self._clock = clock

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> "LocalStream":
        """The take, opened at once when the model is on disk, with the voice detector when it is
        there and loads (otherwise heard whole, and a missing detector asked for). Otherwise it
        leaves its line and raises SpeechToTextPreparing while the model is downloading or this
        press starts its download (the engine's next look, within seconds, fetches it, even after a
        failure), or SpeechToTextUnavailable when its download failed and its retry waits, or this
        computer can't run it: SpeechToTextBroken when it came out wrong even after a press's extra
        try, SpeechToTextDownloadFailed when its last try failed otherwise (no connection)."""
        installed = on_disk(self._model)
        if installed is not None:
            voices = voice_detector.Voices(self._detector(installed))
            return LocalStream(
                installed, self._model, voices, on_partial, on_checked, kind=kind, take_id=take_id
            )
        state = self._models.state(self._model)
        now = self._clock().timestamp()
        asked = state in ("missing", "failed") and self._models.want(self._model, now)
        log_listened(
            Listened("Parakeet", kind, take_id, 0.0, 0, 0.0, f"not ready: model {state}", True, 0)
        )
        if state == "downloading" or asked:
            raise SpeechToTextPreparing(f"{self._model.name} is still downloading")
        if self._models.broken(self._model, now):
            raise SpeechToTextBroken(f"{self._model.name} downloaded wrong; tried again later")
        if state == "failed":
            raise SpeechToTextDownloadFailed(
                f"{self._model.name} didn't download; tried again soon"
            )
        if state == "unsupported":
            raise SpeechToTextUnsupported(f"{self._model.name} has no runtime on this computer")
        raise SpeechToTextUnavailable(f"{self._model.name} is {state}")

    def _detector(self, installed: Installed) -> voice_detector.VoiceDetector | None:
        """A take's voice detector, or None while its file is missing (asked for, so the engine's
        next look fetches it), downloading or won't load."""
        if on_disk(VOICE_DETECTOR) is None:
            if self._models.state(VOICE_DETECTOR) in ("missing", "failed"):
                self._models.want(VOICE_DETECTOR, self._clock().timestamp())
            return None
        model = _loaded(installed)
        return voice_detector.VoiceDetector(model) if model is not None else None


class LocalStream:
    """One take. Until its first words it looks once a second at the newest audio that holds a
    voice, saying how far it has heard with nothing left to make out. The model hears only the
    voice. However it ends (finished, or dropped by its caller), it leaves one line."""

    def __init__(
        self,
        installed: Installed,
        model: LocalModel,
        voices: voice_detector.Voices,
        on_partial: OnPartial | None,
        on_checked: OnChecked | None,
        *,
        kind: Listening,
        take_id: str | None,
    ) -> None:
        self._installed = installed
        self._model = model
        self._voices = voices
        self._on_partial = on_partial
        self._on_checked = on_checked
        self._kind: Listening = kind
        self._take_id = take_id
        self._began = time.monotonic()  # real clock: measures how long a take lasted
        self._audio = bytearray()
        self._parts: list[str] = []
        self._heard_to = 0
        self._first_words = ""
        self._looked_at = 0
        self._no_words_to = 0
        self._said_heard = -1
        self._looking = False
        self._runs = 0
        self._more = asyncio.Event()
        self._finishing = False
        self._problem: str | None = None
        self._logged = False
        self._listener = asyncio.create_task(self._listen())

    async def send(self, audio: bytes) -> None:
        self._audio += audio
        self._voices.hear(audio)
        self._more.set()

    async def finish(self) -> str:
        """The whole take's text: its part in flight, then what is left in parts, each heard
        within `FINISH_WITHIN` seconds and said as it is (a Retry sends a long take at once).
        Raises SpeechToTextUnavailable when one stalled or failed: never the words of the parts
        before it as if they were the take."""
        finished = time.monotonic()  # real clock: measures how long the finish took
        try:
            try:
                async with asyncio.timeout(FINISH_WITHIN):
                    await self._stop_listening(drop_a_part=False)
                while not self._problem and len(self._audio) - self._heard_to > PART:
                    async with asyncio.timeout(FINISH_WITHIN):
                        await self._hear_a_part()
                async with asyncio.timeout(FINISH_WITHIN):
                    end = len(self._audio)
                    last = await self._hear(self._heard_to, end) if not self._problem else ""
            except TimeoutError:
                self._problem = f"stalled: no text within {FINISH_WITHIN:g} s of finishing"
            except (OSError, RuntimeError) as error:
                self._problem = f"error {type(error).__name__}"
            else:
                self._parts += [last] if last else []
            if not self._parts and self._first_words and not self._problem:
                self._parts = [self._first_words]
            # real clock: measures how long the finish took
            self._ended(f"finished in {time.monotonic() - finished:.1f} s")
        finally:
            await self.close()
        if self._problem:
            raise SpeechToTextUnavailable(f"{self._model.name} {self._problem}")
        return self._text()

    async def close(self) -> None:
        await self._stop_listening(drop_a_part=True)
        self._ended("dropped by Atlas before it finished")

    def _text(self) -> str:
        return " ".join(self._parts)

    async def _listen(self) -> None:
        try:
            await self._say_heard()
            while not self._finishing:
                await self._more.wait()
                self._more.clear()
                heard = len(self._audio)
                if (
                    not self._first_words
                    and heard <= LOOK_UNTIL
                    and heard - self._looked_at >= LOOK_EVERY
                ):
                    await self._look_for_first_words()
                elif heard - self._heard_to >= PART:
                    await self._hear_a_part()
                await self._say_heard()
        except (OSError, RuntimeError) as error:
            self._problem = f"error {type(error).__name__} while it was spoken"

    async def _say_heard(self) -> None:
        """Until the first words, how far the take was heard with nothing left to make out, when
        that moved on: past no voice, and past a voice only once it is over and heard to its end
        with no words."""
        if self._first_words or not self._on_checked:
            return
        heard = self._voices.quiet_to(self._no_words_to) * 1000 // A_SECOND
        if heard > self._said_heard:
            self._said_heard = heard
            await self._on_checked(heard, self._voices.checked)

    async def _look_for_first_words(self) -> None:
        start, self._looked_at = max(0, self._looked_at - LOOK_BACK), len(self._audio)
        if not self._voices.found(start, self._looked_at):
            self._no_words_to = self._looked_at
            return
        self._looking = True
        try:
            words = await self._hear(start, self._looked_at)
        finally:
            self._looking = False
        if spoken(words):
            self._first_words = words
            if self._on_partial:
                await self._on_partial(words)
        else:
            self._no_words_to = self._looked_at

    async def _hear_a_part(self) -> None:
        end = self._heard_to + PART
        cut = _pause(self._audio, end - PAUSE_WITHIN, end)
        part = await self._hear(self._heard_to, cut)
        self._parts += [part] if part else []
        self._heard_to = cut
        if self._on_partial and self._parts:
            await self._on_partial(self._text())
        elif not self._parts:
            self._no_words_to = max(self._no_words_to, cut)
            await self._say_heard()

    async def _stop_listening(self, *, drop_a_part: bool) -> None:
        """A look in flight is dropped; a part in flight is waited for unless `drop_a_part`."""
        self._finishing = True
        self._more.set()
        if self._looking or drop_a_part:
            self._listener.cancel()
        await asyncio.wait([self._listener])

    async def _hear(self, start: int, end: int) -> str:
        """What the model hears in the take's `start:end`, its voice alone; nothing when it holds
        none."""
        pcm = self._voices.only_voice(start, bytes(self._audio[start:end]))
        if not any(pcm):
            return ""
        self._runs += 1
        return await _transcribe(self._installed, self._model, _with_short_pauses(pcm))

    def _ended(self, closed: str) -> None:
        if self._logged:
            return
        self._logged = True
        runs = "1 run" if self._runs == 1 else f"{self._runs} runs"
        closed = f"{closed} after {runs}"
        if self._problem:
            closed = f"{closed}, {self._problem}"
        log_listened(
            Listened(
                "Parakeet",
                self._kind,
                self._take_id,
                len(self._audio) / A_SECOND,
                len(self._audio),
                time.monotonic() - self._began,  # real clock: measures how long a take lasted
                closed,
                self._problem is not None,
                len(self._text().split()),
            )
        )


async def warm_up(model: LocalModel) -> None:
    installed = on_disk(model)
    if installed is not None:
        if on_disk(VOICE_DETECTOR) is not None:
            _loaded(installed)
        await _transcribe(installed, model, bytes(A_SECOND // 2))


_UNLOADABLE: set[str] = set()


def _loaded(installed: Installed) -> voice_detector.Model | None:
    """The voice detector's model, or None when it won't load (a file of the right size that
    isn't the model, or ONNX Runtime failing), said in the log once per reason."""
    try:
        return voice_detector.session_at(installed.weights(VOICE_DETECTOR))
    except Exception as error:  # noqa: BLE001 - ONNX Runtime raises its own, unexported errors
        reason = f"{type(error).__name__}: {error}"
        if reason not in _UNLOADABLE:
            _UNLOADABLE.add(reason)
            logger.warning(
                "The voice detector won't load (%s); takes are heard without it", reason[:300]
            )
        return None


async def _transcribe(installed: Installed, model: LocalModel, pcm: bytes) -> str:
    with tempfile.TemporaryDirectory(prefix="atlas-take-") as folder:
        take, text = Path(folder) / "take.wav", Path(folder) / "take.txt"
        with wave.open(str(take), "wb") as audio:
            audio.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            audio.writeframes(pcm)
        await installed.run(
            "transcribe",
            str(take),
            "--model",
            str(installed.weights(model)),
            "--device",
            "cpu",
            "-o",
            str(text),
        )
        return text.read_text().strip()


def _with_short_pauses(pcm: bytes) -> bytes:
    """`pcm` with each stretch of quiet longer than `_LONGEST_QUIET` cut to `_PAUSE`."""
    samples = np.frombuffer(pcm, dtype=np.int16)
    frame = _FRAME // 2
    frames = len(samples) // frame
    whole = samples[: frames * frame].reshape(-1, frame).astype(np.float32)
    loud = np.sqrt((whole**2).mean(axis=1)) >= _QUIET
    keep = np.ones(len(samples), dtype=bool)
    quiet_from: int | None = None
    for at in range(frames + 1):
        if at < frames and not loud[at]:
            quiet_from = at if quiet_from is None else quiet_from
            continue
        if quiet_from is not None and (at - quiet_from) * _FRAME > _LONGEST_QUIET:
            keep[quiet_from * frame + _PAUSE // 4 : at * frame - _PAUSE // 4] = False
        quiet_from = None
    return samples[keep].tobytes()


def _pause(audio: bytearray, start: int, end: int) -> int:
    samples = np.frombuffer(bytes(audio[start:end]), dtype=np.int16).astype(np.float32)
    frames = samples[: len(samples) // (_FRAME // 2) * (_FRAME // 2)].reshape(-1, _FRAME // 2)
    quietest = int(np.argmin(np.abs(frames).mean(axis=1)))
    return start + quietest * _FRAME + _FRAME // 2
