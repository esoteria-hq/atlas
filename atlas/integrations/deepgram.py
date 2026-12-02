"""Deepgram's batch Listen API: a whole recording sent once, heard by Nova-3 with each word's time
and speaker (docs/adr/2026-10-09-deepgram-speech-to-text-through-the-server.md). `listen` is the
one request, which meetings make for their stereo recordings (`atlas.voice.meeting_stt`);
`transcribe` hears one file the user sent as a single channel, its voices numbered as they first
speak. Every request sends `mip_opt_out`, so Deepgram never trains on Atlas audio. Every session
of Deepgram listening, these and the live takes (`atlas.voice.deepgram_stt`), leaves one log line
as it ends (`log_listened`)."""

import asyncio
import logging
import time
from collections.abc import AsyncIterable, AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast, runtime_checkable

import httpx

from atlas import config
from atlas.text_security import redact

type Json = dict[str, Any]

logger = logging.getLogger(__name__)

KEY_NAME = "DEEPGRAM_API_KEY"
LISTEN_URL = "https://api.deepgram.com/v1/listen"
# A 200 MB recording takes Deepgram minutes to hear.
_TIMEOUT = httpx.Timeout(1800.0, connect=10.0)
# A speaker's turn this long breaks at the next sentence's end, so a long stretch keeps its times.
TURN_SECONDS = 30.0
SENTENCE_ENDS = (".", "?", "!")


class ListenFailed(Exception):
    """Deepgram refused or didn't answer; the message says so in words for the model, which a failed
    step also shows the user, so it calls Deepgram "Atlas's transcription"."""


@dataclass(frozen=True)
class Turn:
    """One speaker's words, from `at_sec` seconds into the recording."""

    at_sec: float
    speaker: str
    text: str


@dataclass(frozen=True)
class Transcript:
    """Who said what on a recording, turn by turn, and how long it runs."""

    turns: tuple[Turn, ...]
    seconds: float

    @property
    def speakers(self) -> int:
        return len({turn.speaker for turn in self.turns})


@runtime_checkable
class Transcriber(Protocol):
    """Hears one recording the user sent (`Deepgram`, or a test's fake), `about` naming it (the
    message file's id) in the log, never its contents."""

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript: ...


type Listening = Literal["dictation", "compose", "meeting", "file"]


@dataclass(frozen=True)
class Listened:
    """How one session of Deepgram listening went, for its one log line (`log_listened`): never
    its audio or its words. `audio_seconds` is None when no one measured it (a recording Deepgram
    never answered for); `closed` is how it ended (a socket's close code and reason, an HTTP
    status and Deepgram's reason, or the error); `failed` says it ended badly."""

    kind: Listening
    about: str | None
    audio_seconds: float | None
    audio_bytes: int
    open_seconds: float
    closed: str
    failed: bool
    words: int


def log_listened(listened: Listened) -> None:
    """The one line a listening session leaves as it ends: INFO when it ended well, WARNING when
    it failed or closed abnormally. Deepgram listening has no price here, so the line carries its
    length in place of a cost."""
    named = f" {listened.about}" if listened.about else ""
    if listened.kind in ("dictation", "compose") and listened.about:
        named = f" take {listened.about}"
    logger.log(
        logging.WARNING if listened.failed else logging.INFO,
        "Deepgram %s%s %s: %s s of audio sent (%d bytes), open %.1f s, closed %s,"
        " %d words returned",
        listened.kind,
        named,
        "failed" if listened.failed else "ended",
        "?" if listened.audio_seconds is None else f"{listened.audio_seconds:.1f}",
        listened.audio_bytes,
        listened.open_seconds,
        redact(listened.closed),
        listened.words,
    )


class _Counted:
    """Audio passed on as it is read, counting its bytes."""

    def __init__(self, audio: AsyncIterable[bytes]) -> None:
        self._audio = audio
        self.bytes = 0

    async def __aiter__(self) -> AsyncIterator[bytes]:
        async for chunk in self._audio:
            self.bytes += len(chunk)
            yield chunk


def _words(body: Json) -> int:
    """How many words Deepgram heard across every channel of its answer."""
    return sum(
        len(alternatives[0].get("words", []))
        for channel in body.get("results", {}).get("channels", [])
        if (alternatives := channel.get("alternatives"))
    )


def refusal_words(response: httpx.Response) -> str:
    """Deepgram's own words for a refusal, for a developer's log: its `err_msg`, else the start
    of what it answered."""
    try:
        said: object = response.json()
    except ValueError:
        said = None
    message = cast(Json, said).get("err_msg") if isinstance(said, dict) else None
    return str(message) if message else response.text[:200]


class Deepgram:
    def __init__(self, key: str, http: httpx.AsyncClient | None = None) -> None:
        self._key = key
        self._http = http

    async def listen(
        self,
        audio: AsyncIterable[bytes],
        media_type: str,
        *,
        multichannel: bool = False,
        keyterms: Sequence[str] = (),
        kind: Listening = "file",
        about: str | None = None,
    ) -> Json:
        """Deepgram's answer for one recording of `media_type`: Nova-3 with speakers, smart
        formatting, punctuation and the language found; each channel apart when
        `multichannel`; listening for `keyterms`, which the caller keeps within Deepgram's
        limits. Leaves one line as it ends, however it ends (`log_listened`), as `kind` and
        `about` name it. Raises ListenFailed."""
        sent = _Counted(audio)
        began = time.monotonic()  # real clock: measures how long the listen took
        body: Json | None = None
        closed = ""
        try:
            response = await self._post(
                sent, media_type, multichannel=multichannel, keyterms=keyterms
            )
            closed = f"HTTP {response.status_code}"
            if response.is_error:
                closed += f" ({refusal_words(response)})"
                raise ListenFailed(_refusal(response.status_code))
            answer: Json = response.json()
            body = answer
            return answer
        except ListenFailed as failed:
            if failed.__cause__ is not None:
                closed = f"error {type(failed.__cause__).__name__}"
            raise
        except asyncio.CancelledError:
            closed = "cancelled"
            raise
        except BaseException as error:
            # The audio couldn't be read while it was sent (OSError), or the answer wasn't JSON.
            closed = ", ".join(filter(None, (closed, f"error {type(error).__name__}")))
            raise
        finally:
            seconds = (body or {}).get("metadata", {}).get("duration")
            log_listened(
                Listened(
                    kind,
                    about,
                    float(seconds) if seconds is not None else None,
                    sent.bytes,
                    time.monotonic() - began,  # real clock: measures how long the listen took
                    closed,
                    body is None,
                    _words(body or {}),
                )
            )

    async def _post(
        self,
        audio: AsyncIterable[bytes],
        media_type: str,
        *,
        multichannel: bool,
        keyterms: Sequence[str],
    ) -> httpx.Response:
        params = (
            ("model", "nova-3"),
            ("diarize", "true"),
            *([("multichannel", "true")] if multichannel else []),
            ("smart_format", "true"),
            ("punctuate", "true"),
            ("detect_language", "true"),
            ("mip_opt_out", "true"),
            *(("keyterm", term) for term in keyterms),
        )
        headers = {"Authorization": f"Token {self._key}", "Content-Type": media_type}
        async with httpx.AsyncClient(timeout=_TIMEOUT) as owned:
            try:
                response = await (self._http or owned).post(
                    LISTEN_URL, params=params, headers=headers, content=audio
                )
            except httpx.HTTPError as error:
                raise ListenFailed(_NO_ANSWER) from error
        return response

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        """One file the user sent, heard as one channel: its turns, each voice "Speaker 1",
        "Speaker 2" in the order they first speak; its line names it by `about` (the message
        file's id). Raises ListenFailed."""
        heard = await self.listen(audio, media_type, about=about)
        # A long call's answer holds tens of thousands of words.
        return await asyncio.to_thread(transcript_from, heard)


def deepgram_from_config() -> Deepgram | None:
    """Deepgram with the server's key, read once as the engine starts; None without one."""
    key = config.secret(KEY_NAME)
    return Deepgram(key) if key else None


def transcript_from(body: Json) -> Transcript:
    """The turns of a one-channel answer: a new turn when the speaker changes, or after a
    sentence that ends `TURN_SECONDS` or more into the turn."""
    channels: list[Json] = body.get("results", {}).get("channels", [])
    alternatives: list[Json] = channels[0].get("alternatives", []) if channels else []
    words: list[Json] = alternatives[0].get("words", []) if alternatives else []
    numbers: dict[int, str] = {}
    turns: list[Turn] = []
    # When the last word heard ended.
    end = 0.0
    for word in words:
        voice = int(word.get("speaker", 0))
        speaker = numbers.setdefault(voice, f"Speaker {len(numbers) + 1}")
        text = str(word.get("punctuated_word") or word.get("word", ""))
        at = float(word.get("start", 0))
        last = turns[-1] if turns else None
        if last and last.speaker == speaker and not _ended(last, end):
            turns[-1] = Turn(last.at_sec, speaker, f"{last.text} {text}")
        else:
            turns.append(Turn(at, speaker, text))
        end = float(word.get("end", at))
    seconds = float(body.get("metadata", {}).get("duration") or 0)
    return Transcript(tuple(turns), seconds)


def _ended(turn: Turn, end: float) -> bool:
    return end - turn.at_sec >= TURN_SECONDS and turn.text.endswith(SENTENCE_ENDS)


# Shown to the model and, on a failed step, to the user: Deepgram is "Atlas's transcription".
_NO_ANSWER = (
    "Atlas's transcription didn't answer, so Atlas couldn't listen to the recording. "
    "Try again soon."
)


def _refusal(status: int) -> str:
    match status:
        case 401 | 402 | 403:
            return (
                "Atlas's transcription refused its key, so Atlas can't listen to audio until it's"
                " fixed on Atlas's server. Tell the user that's on Atlas's side."
            )
        case 400 | 413 | 415:
            return (
                "Atlas couldn't hear this file's audio: it may be damaged, or not a recording"
                " it reads. Ask the user for an MP3, M4A or WAV of it."
            )
        case 429:
            return "Atlas's transcription is busy listening to other audio. Try again in a minute."
        case _:
            return _NO_ANSWER
