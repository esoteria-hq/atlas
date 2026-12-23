"""A take heard in whole stretches by a model that takes a recording at a time: a local model on
this computer (`voice.local_stt`) or a cloud service's batch request (`voice.cloud_stt`). Until its
first words it looks once a second at the newest audio (filtering to voice when a detector is
given, saying how far it has heard with nothing left to make out); a long take is heard in parts
cut where the user paused. Each take leaves one line (`listened.log_listened`)."""

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import numpy as np

from atlas.listened import Listened, Listening, log_listened
from atlas.voice import voice_detector
from atlas.voice.stt import (
    FINISH_WITHIN,
    OnChecked,
    OnPartial,
    SpeechKeyRefused,
    SpeechToTextUnavailable,
    spoken,
)

# 16 kHz mono PCM16, two bytes a sample.
A_SECOND = 32_000
LOOK_EVERY = A_SECOND
# Once the voice detector sees speech, check for first words after 0.5 s instead of waiting 1.0 s.
FIRST_LOOK_EVERY = A_SECOND // 2
# Each look hears from this far before where the last one ended: a word cut there is heard whole.
LOOK_BACK = A_SECOND
PART = 20 * A_SECOND
# Looks go on until the first part is heard: a tapped press waits 12 s after its tone for words.
LOOK_UNTIL = PART
PAUSE_WITHIN = 4 * A_SECOND
# Overlap ASR while speaking: sequential rounds pace themselves to max(speculate_every, round time)
# so slower hardware streams at its own sustainable cadence instead of shutting off permanently.
SPECULATE_EVERY = A_SECOND * 2 // 5
CLOUD_SPECULATE_EVERY = A_SECOND * 6 // 5
_OFFLOAD_VAD_BYTES = A_SECOND // 2
_FRAME = A_SECOND // 20

type Hear = Callable[[bytes], Awaitable[str]]


@dataclass
class _Round:
    start: int
    end: int
    words: str | None = None
    in_flight: bool = False
    elapsed: float = 0.0


class WholeTakeStream:
    """One take heard by `hear` (16 kHz mono PCM16 in, text out). However it ends (finished, or
    dropped by its caller), it leaves one line."""

    def __init__(
        self,
        hear: Hear,
        on_partial: OnPartial | None,
        *,
        by: str,
        sent: bool,
        kind: Listening,
        take_id: str | None,
        voices: voice_detector.Voices | None = None,
        on_checked: OnChecked | None = None,
        finish_within: float = FINISH_WITHIN,
        on_close: Callable[[], Awaitable[None]] | None = None,
        speculate: bool = False,
        speculate_every: int = SPECULATE_EVERY,
    ) -> None:
        self._hear_with = hear
        self._on_partial = on_partial
        self._by = by
        self._sent = sent
        self._kind: Listening = kind
        self._take_id = take_id
        self._voices = voices if voices is not None else voice_detector.Voices(None)
        self._on_checked = on_checked
        self._finish_within = finish_within
        self._on_close = on_close
        self._speculate = speculate
        self._speculate_every = speculate_every
        self._began = time.monotonic()  # real clock: measures how long a take lasted
        self._audio = bytearray()
        self._parts: list[str] = []
        self._heard_to = 0
        self._first_words = ""
        self._last_partial: str | None = None
        self._looked_at = 0
        self._no_words_to = 0
        self._said_heard = -1
        self._round: _Round | None = None
        self._runs = 0
        self._more = asyncio.Event()
        self._finishing = False
        self._problem: str | None = None
        self._refused: SpeechKeyRefused | None = None
        self._logged = False
        self._listener = asyncio.create_task(self._listen())

    async def send(self, audio: bytes) -> None:
        self._audio += audio
        if self._voices.checked and len(audio) >= _OFFLOAD_VAD_BYTES:
            await asyncio.to_thread(self._voices.hear, audio)
        else:
            self._voices.hear(audio)
        self._more.set()

    async def finish(self) -> str:
        """The whole take's text: its part in flight, then what is left in parts, each heard
        within `finish_within` seconds and said as it is (a Retry sends a long take at once).
        Raises SpeechKeyRefused when the provider refused the key, or SpeechToTextUnavailable when
        a part stalled or failed: never the words of the parts before it as if they were the
        take."""
        finished = time.monotonic()  # real clock: measures how long the finish took
        try:
            try:
                async with asyncio.timeout(self._finish_within):
                    reused = await self._stop_listening(drop_a_part=False)
                if reused:
                    last = (self._round.words if self._round else None) or ""
                else:
                    while not self._problem and len(self._audio) - self._heard_to > PART:
                        async with asyncio.timeout(self._finish_within):
                            await self._hear_a_part()
                    async with asyncio.timeout(self._finish_within):
                        end = len(self._audio)
                        last = await self._hear(self._heard_to, end) if not self._problem else ""
            except TimeoutError:
                self._problem = f"stalled: no text within {self._finish_within:g} s of finishing"
            except SpeechKeyRefused as refused:
                self._refused = refused
                self._problem = "the key was refused"
            except (OSError, RuntimeError, SpeechToTextUnavailable) as error:
                self._problem = f"error {type(error).__name__}"
            else:
                self._parts += [last] if last else []
            # An early reading can omit a correction. Compose may change the user's
            # computer, so a blank final reading must stay blank.
            if (
                self._kind != "compose"
                and not self._parts
                and self._first_words
                and not self._problem
            ):
                self._parts = [self._first_words]
            # real clock: measures how long the finish took
            self._ended(f"finished in {time.monotonic() - finished:.1f} s")
        finally:
            await self.close()
        if self._refused is not None and not self._parts:
            raise self._refused
        if self._problem:
            raise SpeechToTextUnavailable(f"{self._by} {self._problem}")
        return self._text()

    async def close(self) -> None:
        try:
            await self._stop_listening(drop_a_part=True)
            self._ended("dropped by Atlas before it finished")
        finally:
            if self._on_close is not None:
                on_close, self._on_close = self._on_close, None
                await on_close()

    def _text(self) -> str:
        return " ".join(self._parts)

    def _text_with(self, tail: str) -> str:
        if not self._parts:
            return tail
        return f"{' '.join(self._parts)} {tail}" if tail else " ".join(self._parts)

    async def _emit_partial(self, text: str) -> None:
        if self._on_partial and not self._finishing and text != self._last_partial:
            self._last_partial = text
            await self._on_partial(text)

    async def _listen(self) -> None:
        try:
            await self._say_heard()
            while not self._finishing:
                await self._more.wait()
                self._more.clear()
                heard = len(self._audio)
                look_every = (
                    FIRST_LOOK_EVERY
                    if self._voices.checked
                    and self._voices.found(max(0, self._looked_at - LOOK_BACK), heard)
                    else LOOK_EVERY
                )
                if (
                    not self._first_words
                    and heard <= LOOK_UNTIL
                    and heard - self._looked_at >= look_every
                ):
                    await self._look_for_first_words()
                elif heard - self._heard_to >= PART:
                    await self._hear_a_part()
                elif self._should_speculate(heard):
                    await self._speculate_open_part()
                await self._say_heard()
        except SpeechKeyRefused as refused:
            self._refused = refused
            self._problem = "the key was refused while it was spoken"
        except (OSError, RuntimeError, SpeechToTextUnavailable) as error:
            self._problem = f"error {type(error).__name__} while it was spoken"

    def _should_speculate(self, heard: int) -> bool:
        if not self._speculate or not self._first_words:
            return False
        covered = (
            self._round.end
            if self._round is not None and self._round.start == self._heard_to
            else self._heard_to
        )
        if not self._voices.found(covered, heard):
            return False
        # Fire immediately once the detector confirms a quiet tail so release reuses the round
        # instead of waiting out the cadence interval.
        if self._voices.has_quiet_tail(heard):
            return True
        return heard - covered >= self._speculate_every

    async def _say_heard(self) -> None:
        """Until the first words, how far the take was heard with nothing left to make out, when
        that moved on: past no voice, and past a voice only once it is over and heard to its end
        with no words."""
        if self._first_words or self._finishing or not self._on_checked:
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
        current = _Round(start=start, end=self._looked_at, in_flight=True)
        self._round = current
        started = time.monotonic()  # real clock: measures round duration for adaptive pacing
        try:
            words = await self._hear(start, self._looked_at)
        finally:
            current.in_flight = False
            # real clock: measures round duration for adaptive pacing
            current.elapsed = time.monotonic() - started
        current.words = words
        if spoken(words):
            self._first_words = words
            await self._emit_partial(words)
        else:
            self._no_words_to = self._looked_at

    async def _speculate_open_part(self) -> None:
        start = self._heard_to
        end = len(self._audio)
        current = _Round(start=start, end=end, in_flight=True)
        self._round = current
        started = time.monotonic()  # real clock: measures round duration for adaptive pacing
        try:
            words = await self._hear(start, end)
        finally:
            current.in_flight = False
            # real clock: measures round duration for adaptive pacing
            current.elapsed = time.monotonic() - started
        current.words = words
        if spoken(words):
            await self._emit_partial(self._text_with(words))

    async def _hear_a_part(self) -> None:
        end = self._heard_to + PART
        cut = pause(self._audio, end - PAUSE_WITHIN, end)
        part = await self._hear(self._heard_to, cut)
        self._parts += [part] if part else []
        self._heard_to = cut
        self._round = None
        if self._parts:
            await self._emit_partial(self._text())
        else:
            self._no_words_to = max(self._no_words_to, cut)
            await self._say_heard()

    def _has_voice_after(self, offset: int) -> bool:
        return offset < len(self._audio) and self._voices.found(offset, len(self._audio))

    def _round_covers_tail(self) -> bool:
        current = self._round
        return (
            current is not None
            and current.start == self._heard_to
            and not self._has_voice_after(current.end)
        )

    async def _stop_listening(self, *, drop_a_part: bool) -> bool:
        """Wait for a part or an identical in-flight round, or reuse a completed round covering
        the whole tail unless `drop_a_part`."""
        self._finishing = True
        self._more.set()
        current = self._round
        in_flight = current is not None and current.in_flight
        covers = not drop_a_part and self._round_covers_tail()
        ready_reuse = covers and not in_flight and current is not None and current.words is not None
        keep_in_flight = covers and in_flight
        if drop_a_part or (in_flight and not keep_in_flight):
            self._listener.cancel()
        await asyncio.wait([self._listener])
        return (
            (ready_reuse or keep_in_flight)
            and self._round is current
            and current is not None
            and current.words is not None
            and not self._problem
            and self._round_covers_tail()
        )

    async def _hear(self, start: int, end: int) -> str:
        """What the model hears in the take's `start:end`, its voice alone; nothing when it holds
        none."""
        if start >= end or not self._voices.found(start, end):
            return ""
        effective_end = self._voices.voice_end(start, end)
        if effective_end <= start:
            return ""
        pcm = self._voices.only_voice(start, bytes(self._audio[start:effective_end]))
        if pcm.count(0) == len(pcm):
            return ""
        self._runs += 1
        return await self._hear_with(pcm)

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
                self._by,
                self._kind,
                self._take_id,
                len(self._audio) / A_SECOND,
                len(self._audio),
                time.monotonic() - self._began,  # real clock: measures how long a take lasted
                closed,
                self._problem is not None,
                len(self._text().split()),
                sent=self._sent,
            )
        )


def pause(audio: bytearray, start: int, end: int) -> int:
    """Where in `audio[start:end]` the user paused: the middle of its quietest 50 ms."""
    samples = np.frombuffer(bytes(audio[start:end]), dtype=np.int16).astype(np.float32)
    frames = samples[: len(samples) // (_FRAME // 2) * (_FRAME // 2)].reshape(-1, _FRAME // 2)
    quietest = int(np.argmin(np.abs(frames).mean(axis=1)))
    return start + quietest * _FRAME + _FRAME // 2
