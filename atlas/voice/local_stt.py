"""SpeechToText on this computer: the chosen local model run through the pinned runtime, so the
user's speech never leaves it. Each take, opened or not, leaves one line
(`listened.log_listened`)."""

import asyncio
import json
import tempfile
import time
import wave
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import numpy as np

from atlas.listened import Listened, Listening, log_listened
from atlas.local_models import Installed, LocalModels, on_disk
from atlas.speech_models import LocalModel
from atlas.voice.stt import (
    FINISH_WITHIN,
    OnChecked,
    OnPartial,
    SpeechToTextPreparing,
    SpeechToTextUnavailable,
)

A_SECOND = 32_000
LOOK_EVERY = A_SECOND
LOOK_UNTIL = 8 * A_SECOND
# Each look hears from this far before where the last one ended: a word cut there is heard whole.
LOOK_BACK = A_SECOND
PART = 20 * A_SECOND
PAUSE_WITHIN = 4 * A_SECOND
_FRAME = A_SECOND // 20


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
        """The take, opened at once when the model is on disk. Otherwise it leaves its line and
        raises SpeechToTextPreparing while the model is downloading or this press starts its
        download (the engine's next look, within seconds, fetches it, even after a failure), or
        SpeechToTextUnavailable when its download failed and its retry waits, or this computer
        can't run it."""
        installed = on_disk(self._model)
        if installed is not None:
            return LocalStream(
                installed, self._model, on_partial, on_checked, kind=kind, take_id=take_id
            )
        state = self._models.state(self._model)
        now = self._clock().timestamp()
        asked = state in ("missing", "failed") and self._models.want(self._model, now)
        log_listened(
            Listened("Parakeet", kind, take_id, 0.0, 0, 0.0, f"not ready: model {state}", True, 0)
        )
        if state == "downloading" or asked:
            raise SpeechToTextPreparing(f"{self._model.name} is still downloading")
        raise SpeechToTextUnavailable(f"{self._model.name} is {state}")


class LocalStream:
    """One take. Until its first words it looks at the newest audio once a second, saying how far
    it has heard. However it ends (finished, or dropped by its caller), it leaves one line."""

    def __init__(
        self,
        installed: Installed,
        model: LocalModel,
        on_partial: OnPartial | None,
        on_checked: OnChecked | None,
        *,
        kind: Listening,
        take_id: str | None,
    ) -> None:
        self._installed = installed
        self._model = model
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
                    rest = bytes(self._audio[self._heard_to :])
                    last = await self._hear(rest) if any(rest) and not self._problem else ""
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
            if self._on_checked:
                await self._on_checked(0)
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
            self._problem = f"error {type(error).__name__} while it was spoken"

    async def _look_for_first_words(self) -> None:
        start, self._looked_at = max(0, self._looked_at - LOOK_BACK), len(self._audio)
        self._looking = True
        try:
            self._runs += 1
            pcm = bytes(self._audio[start : self._looked_at])
            words, ends = await _transcribe_timed(self._installed, self._model, pcm)
        finally:
            self._looking = False
        if words:
            self._first_words = words
            if self._on_partial:
                await self._on_partial(words, (start + round(ends * A_SECOND)) * 1000 // A_SECOND)
        elif self._on_checked:
            await self._on_checked(self._looked_at * 1000 // A_SECOND)

    async def _hear_a_part(self) -> None:
        end = self._heard_to + PART
        cut = _pause(self._audio, end - PAUSE_WITHIN, end)
        part = await self._hear(bytes(self._audio[self._heard_to : cut]))
        self._parts += [part] if part else []
        self._heard_to = cut
        if self._on_partial and self._parts:
            await self._on_partial(self._text(), cut * 1000 // A_SECOND)
        elif self._on_checked:
            await self._on_checked(cut * 1000 // A_SECOND)

    async def _stop_listening(self, *, drop_a_part: bool) -> None:
        """A look in flight is dropped; a part in flight is waited for unless `drop_a_part`."""
        self._finishing = True
        self._more.set()
        if self._looking or drop_a_part:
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
    installed = on_disk(model)
    if installed is not None:
        await _transcribe(installed, model, bytes(A_SECOND // 2))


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


async def _transcribe_timed(
    installed: Installed, model: LocalModel, pcm: bytes
) -> tuple[str, float]:
    """`pcm`'s words, and how far into it, in seconds, the last one ends."""
    with tempfile.TemporaryDirectory(prefix="atlas-look-") as folder:
        heard, said = Path(folder) / "heard", Path(folder) / "said"
        heard.mkdir()
        said.mkdir()
        with wave.open(str(heard / "look.wav"), "wb") as audio:
            audio.setparams((1, 2, 16_000, 0, "NONE", "not compressed"))
            audio.writeframes(pcm)
        await installed.run(
            "transcribe",
            str(heard),
            "--model",
            str(installed.weights(model)),
            "--device",
            "cpu",
            "--word-times",
            "--format",
            "json",
            "--output-dir",
            str(said),
        )
        heard_words: Any = json.loads((said / "look.json").read_text()).get("words")
        words = cast(list[dict[str, Any]], heard_words or [])
    text = " ".join(str(word["word"]).strip() for word in words).strip()
    return text, max((float(word["end"]) for word in words), default=0.0)


def _pause(audio: bytearray, start: int, end: int) -> int:
    samples = np.frombuffer(bytes(audio[start:end]), dtype=np.int16).astype(np.float32)
    frames = samples[: len(samples) // (_FRAME // 2) * (_FRAME // 2)].reshape(-1, _FRAME // 2)
    quietest = int(np.argmin(np.abs(frames).mean(axis=1)))
    return start + quietest * _FRAME + _FRAME // 2
