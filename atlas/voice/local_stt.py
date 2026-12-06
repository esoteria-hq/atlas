"""SpeechToText on this computer: the chosen local model (Parakeet v3 unless the user chose
another) run through the pinned runtime (`atlas.local_models`), so the user's speech never leaves
it. A take keeps its audio in memory. Until its first words are heard it is heard again about
every second, so a tapped press, which the desktop ends after 4 s without words, gets them. A long
take is heard in parts while the user speaks, each cut where they paused, so only the last part
is left to hear once they let go: the desktop waits 4 s for the text, and a two-minute take heard
whole takes longer than that. Each take, opened or not, leaves one line
(`listened.log_listened`)."""

import asyncio
import tempfile
import time
import wave
from pathlib import Path

import numpy as np

from atlas.listened import Listened, Listening, log_listened
from atlas.local_models import ENGINE, Installed, LocalModels, on_disk
from atlas.speech_models import LocalModel
from atlas.voice.stt import OnPartial, SpeechToTextPreparing, SpeechToTextUnavailable

# 16 kHz mono PCM16: two bytes a sample.
A_SECOND = 32_000
# New audio between two looks for the first words, and how far into the take they go on.
LOOK_EVERY = A_SECOND
LOOK_UNTIL = 8 * A_SECOND
# A long take is heard in parts about this long, each cut at the quietest moment of its last
# `PAUSE_WITHIN`, so a word is rarely cut in two.
PART = 20 * A_SECOND
PAUSE_WITHIN = 4 * A_SECOND
_FRAME = A_SECOND // 20
# Seconds the last part may take before the take keeps what it already heard.
FINISH_WITHIN = 30.0


class LocalStt:
    """Hears each take with `model`, once it is on disk; `models` follows its download (the
    engine's own, `local_models.ENGINE`, unless a test gives another)."""

    def __init__(self, model: LocalModel, models: LocalModels = ENGINE) -> None:
        self._models = models
        self._model = model

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> "LocalStream":
        """The take, opened at once when the model is on disk. Otherwise it leaves its line and
        raises SpeechToTextPreparing while the model is missing or downloading (asking for it),
        SpeechToTextUnavailable when its download failed (asking again) or this computer can't
        run it."""
        installed = on_disk(self._model)
        if installed is not None:
            return LocalStream(installed, self._model, on_partial, kind=kind, take_id=take_id)
        state = self._models.state(self._model)
        if state in ("missing", "failed"):
            self._models.want(self._model)
        log_listened(
            Listened("Parakeet", kind, take_id, 0.0, 0, 0.0, f"not ready: model {state}", True, 0)
        )
        if state in ("missing", "downloading"):
            raise SpeechToTextPreparing(f"{self._model.name} is still downloading")
        raise SpeechToTextUnavailable(f"{self._model.name} is {state}")


class LocalStream:
    """One take. However it ends (finished, or dropped by its caller), it leaves one line."""

    def __init__(
        self,
        installed: Installed,
        model: LocalModel,
        on_partial: OnPartial | None,
        *,
        kind: Listening,
        take_id: str | None,
    ) -> None:
        self._installed = installed
        self._model = model
        self._on_partial = on_partial
        self._kind: Listening = kind
        self._take_id = take_id
        self._began = time.monotonic()  # real clock: measures how long a take lasted
        self._audio = bytearray()
        # The parts heard so far, and where the audio not yet in one begins.
        self._parts: list[str] = []
        self._heard_to = 0
        # What the looks for the first words heard, and how much audio the last one had.
        self._first_words = ""
        self._looked_at = 0
        self._looking = False
        self._runs = 0
        self._more = asyncio.Event()
        self._finishing = False
        self._problem: str | None = None
        self._logged = False
        self._listener = asyncio.create_task(self._listen())

    async def send(self, audio: bytes) -> None:
        self._audio += audio
        self._more.set()

    async def finish(self) -> str:
        self._finishing = True
        try:
            await self._stop_listening()
            rest = bytes(self._audio[self._heard_to :])
            finished = time.monotonic()  # real clock: measures how long the last part took
            try:
                async with asyncio.timeout(FINISH_WITHIN):
                    last = await self._hear(rest) if any(rest) else ""
            except TimeoutError:
                self._problem = f"stalled: no text within {FINISH_WITHIN:g} s of finishing"
            except (OSError, RuntimeError) as error:
                self._problem = f"error {type(error).__name__}"
            else:
                self._parts += [last] if last else []
            if not self._parts and self._first_words:
                self._parts = [self._first_words]
            # real clock: measures how long the last part took
            self._ended(f"finished in {time.monotonic() - finished:.1f} s")
        finally:
            await self.close()
        return self._text()

    async def close(self) -> None:
        await self._stop_listening()
        self._ended("dropped by Atlas before it finished")

    def _text(self) -> str:
        return " ".join(self._parts)

    async def _listen(self) -> None:
        """Hears the take while it is spoken, one run at a time: its first words, then its
        parts."""
        try:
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
        except (OSError, RuntimeError) as error:
            # The take goes on: its end is heard whole.
            self._problem = f"error {type(error).__name__} while it was spoken"

    async def _look_for_first_words(self) -> None:
        self._looked_at = len(self._audio)
        self._looking = True
        try:
            words = await self._hear(bytes(self._audio))
        finally:
            self._looking = False
        if words:
            self._first_words = words
            if self._on_partial:
                await self._on_partial(words)

    async def _hear_a_part(self) -> None:
        end = self._heard_to + PART
        cut = _pause(self._audio, end - PAUSE_WITHIN, end)
        part = await self._hear(bytes(self._audio[self._heard_to : cut]))
        self._parts += [part] if part else []
        self._heard_to = cut
        if self._on_partial and self._parts:
            await self._on_partial(self._text())

    async def _stop_listening(self) -> None:
        """Ends the listener: a look for first words is dropped, a part being heard is kept."""
        self._finishing = True
        self._more.set()
        if self._looking:
            self._listener.cancel()
        await asyncio.wait([self._listener])

    async def _hear(self, pcm: bytes) -> str:
        self._runs += 1
        return await _transcribe(self._installed, self._model, pcm)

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
    """Hears half a second of silence with `model`, once it is on disk, so the user's first press
    doesn't pay for loading it: measured, the first run after its download took about 5 s, the
    next ones about 0.5 s."""
    installed = on_disk(model)
    if installed is not None:
        await _transcribe(installed, model, bytes(A_SECOND // 2))


async def _transcribe(installed: Installed, model: LocalModel, pcm: bytes) -> str:
    """`pcm` heard by the runtime as one WAV."""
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


def _pause(audio: bytearray, start: int, end: int) -> int:
    """Where in `audio[start:end]` the user paused: the middle of its quietest 50 ms."""
    samples = np.frombuffer(bytes(audio[start:end]), dtype=np.int16).astype(np.float32)
    frames = samples[: len(samples) // (_FRAME // 2) * (_FRAME // 2)].reshape(-1, _FRAME // 2)
    quietest = int(np.argmin(np.abs(frames).mean(axis=1)))
    return start + quietest * _FRAME + _FRAME // 2
