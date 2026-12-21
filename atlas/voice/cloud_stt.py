"""Speech heard by a cloud service the user brought a key to, through its batch request
(`voice.cloud_speech.hear`): Dictate and Compose's takes (`CloudStt`, heard in whole stretches as
the user speaks, `voice.whole_takes`), a recording or video sent in chat (`CloudFiles`) and a
meeting's recording (`CloudMeetings`). Deepgram streams takes on its own socket and hears whole
recordings with each word's time (`voice.deepgram_stt`, `integrations.deepgram`), so it isn't
heard here. A recording is heard in parts of about `PART_SECONDS`, each cut where the speech
paused; the services here answer with text, not each word's time, so a part's words are spread
evenly across it, and a sent file's voices aren't told apart. A key is read as each take, file or
meeting starts (`provider_keys`), so one saved in Settings is used at once."""

import asyncio
import logging
import tempfile
import time
import wave
from collections.abc import AsyncIterable, Callable, Sequence
from contextlib import nullcontext
from pathlib import Path
from typing import Protocol

import httpx
import numpy as np

from atlas import provider_keys
from atlas.config_voice import voice_language
from atlas.integrations.deepgram import UNREADABLE, ListenFailed, Transcript, transcript_of
from atlas.listened import Listened, Listening, log_listened
from atlas.speech_models import CloudModel
from atlas.voice import cloud_speech, local_stt, voice_detector
from atlas.voice.bleed import RATE
from atlas.voice.local_meeting_stt import NO_SOUND, NoSound, Unreadable, kept, mono, split_channels
from atlas.voice.meeting_stt import Json, MeetingTranscript, turns_from_words
from atlas.voice.stt import OnChecked, OnPartial, SpeechKeyRefused, SpeechToTextUnavailable
from atlas.voice.whole_takes import CLOUD_SPECULATE_EVERY, WholeTakeStream, pause

logger = logging.getLogger(__name__)

PART_SECONDS = 30
# Where in its last seconds a part is cut, at the quietest moment.
_PAUSE_WITHIN = 4
_CLIENT_LIMITS = httpx.Limits(
    max_connections=10,
    max_keepalive_connections=5,
    keepalive_expiry=60.0,
)


class CloudHear(Protocol):
    async def __call__(
        self, model: CloudModel, key: str, wav: bytes, *, language: str | None = None
    ) -> str: ...


async def _hear(model: CloudModel, key: str, wav: bytes, *, language: str | None = None) -> str:
    return await cloud_speech.hear(model, key, wav, language=language)


def _bound_hear(hear: CloudHear, client: httpx.AsyncClient | None) -> CloudHear:
    if client is None or hear is not _hear:
        return hear

    async def bound(model: CloudModel, key: str, wav: bytes, *, language: str | None = None) -> str:
        return await cloud_speech.hear(model, key, wav, language=language, http=client)

    return bound


class _CloudHttpPool:
    """One shared keepalive HTTP client per running event loop so consecutive cloud takes reuse
    TCP/TLS connections instead of paying a fresh handshake on every press."""

    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop | None = None
        self._client: httpx.AsyncClient | None = None

    def client(self) -> httpx.AsyncClient:
        loop = asyncio.get_running_loop()
        if self._loop is not loop or self._client is None or self._client.is_closed:
            self._loop = loop
            self._client = httpx.AsyncClient(limits=_CLIENT_LIMITS)
        return self._client

    async def close(self) -> None:
        client, self._client = self._client, None
        self._loop = None
        if client is not None and not client.is_closed:
            await client.aclose()


_http_pool = _CloudHttpPool()


async def close() -> None:
    """Close the shared cloud STT HTTP client pool."""
    await _http_pool.close()


class CloudStt:
    """Hears each take with `model`, on its provider's servers, with the key saved for it."""

    def __init__(
        self,
        model: CloudModel,
        hear: CloudHear = _hear,
        *,
        fallback_key: Callable[[], str | None] | None = None,
    ) -> None:
        self._model = model
        self._hear = hear
        self._fallback_key = fallback_key

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> WholeTakeStream:
        """The take, opened at once. Without a key it leaves its line and raises
        SpeechKeyRefused, which the desktop says plainly."""
        provider = self._model.provider
        key = provider_keys.value(self._model.key) or (
            self._fallback_key() if self._fallback_key else None
        )
        if key is None:
            log_listened(
                Listened(provider.name, kind, take_id, 0.0, 0, 0.0, "no key", True, 0, sent=True)
            )
            raise SpeechKeyRefused(f"There is no {provider.name} key")
        language = voice_language()
        pooled = _http_pool.client() if self._hear is _hear else None
        hear_call = _bound_hear(self._hear, pooled)
        voices = voice_detector.Voices(local_stt.installed_voice_detector())

        async def hear(pcm: bytes) -> str:
            encoded = await asyncio.to_thread(_encode_audio, pcm)
            return await hear_call(self._model, key, encoded, language=language)

        return WholeTakeStream(
            hear,
            on_partial,
            by=provider.name,
            sent=True,
            kind=kind,
            take_id=take_id,
            voices=voices,
            on_checked=on_checked,
            speculate=True,
            speculate_every=CLOUD_SPECULATE_EVERY,
        )


class CloudFiles:
    """A recording or video the user sent in chat, its sound heard by `model` part by part, one
    voice. Each file leaves one line (`log_listened`)."""

    def __init__(
        self,
        model: CloudModel,
        hear: CloudHear = _hear,
        *,
        fallback_key: Callable[[], str | None] | None = None,
    ) -> None:
        self._model = model
        self._hear = hear
        self._fallback_key = fallback_key

    async def transcribe(
        self, audio: AsyncIterable[bytes], media_type: str, *, about: str | None = None
    ) -> Transcript:
        """Its turns, all "Speaker 1", and how long it runs. Raises ListenFailed with why, in
        words for the model."""
        began = time.monotonic()  # real clock: measures how long the listening took
        provider = self._model.provider
        seconds: float | None = None
        size, words, closed, failed = 0, 0, "receiving", True
        try:
            key = _key(self._model, self._fallback_key)
            with tempfile.TemporaryDirectory(prefix="atlas-file-") as folder:
                sent, sound = Path(folder) / "sent", Path(folder) / "sound.wav"
                size = await kept(audio, sent)
                closed = "decoding"
                seconds = await asyncio.to_thread(mono, sent, sound)
                closed = "hearing"
                heard = await self._words(key, sound, channel=None)
            words, closed, failed = len(heard), "finished", False
            return await asyncio.to_thread(transcript_of, heard, seconds)
        except NoSound:
            closed = "no sound"
            raise ListenFailed(NO_SOUND) from None
        except Unreadable as unreadable:
            closed = f"unreadable ({unreadable})"
            raise ListenFailed(UNREADABLE) from None
        except SpeechToTextUnavailable as unavailable:
            closed = f"{type(unavailable).__name__} while {closed}"
            raise ListenFailed(_said(self._model, unavailable)) from None
        except asyncio.CancelledError:
            closed = f"cancelled while {closed}"
            raise
        finally:
            log_listened(
                Listened(
                    provider.name,
                    "file",
                    about,
                    seconds,
                    size,
                    time.monotonic() - began,  # real clock: measures how long the listening took
                    closed,
                    failed,
                    words,
                    sent=True,
                )
            )

    async def _words(self, key: str, sound: Path, *, channel: int | None) -> list[Json]:
        client_cm = (
            httpx.AsyncClient(limits=_CLIENT_LIMITS) if self._hear is _hear else nullcontext(None)
        )
        async with client_cm as client:
            return await _heard_words(
                _bound_hear(self._hear, client), self._model, key, sound, channel
            )


class CloudMeetings:
    """A meeting's stereo recording (the far side on channel zero, the user's mic on one), each
    channel heard by `model` part by part once speaker bleed is cancelled from the mic."""

    def __init__(
        self,
        model: CloudModel,
        hear: CloudHear = _hear,
        *,
        fallback_key: Callable[[], str | None] | None = None,
    ) -> None:
        self._model = model
        self._hear = hear
        self._fallback_key = fallback_key

    async def transcribe(
        self,
        audio: Path,
        speakers: list[Json],
        asides: list[Json],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        """The recording's turns. Raises ValueError with why, as the Deepgram meetings do."""
        try:
            key = _key(self._model, self._fallback_key)
            with tempfile.TemporaryDirectory(prefix="atlas-meeting-") as folder:
                remote, mic = Path(folder) / "remote.wav", Path(folder) / "mic.wav"
                late = await asyncio.to_thread(split_channels, audio, remote, mic)
                client_cm = (
                    httpx.AsyncClient(limits=_CLIENT_LIMITS)
                    if self._hear is _hear
                    else nullcontext(None)
                )
                async with client_cm as client:
                    hear_call = _bound_hear(self._hear, client)
                    far_words = await _heard_words(hear_call, self._model, key, remote, 0)
                    mic_words = await _heard_words(hear_call, self._model, key, mic, 1)
        except SpeechToTextUnavailable as unavailable:
            raise ValueError(_said(self._model, unavailable)) from None
        turns = await asyncio.to_thread(turns_from_words, far_words + mic_words, speakers, asides)
        return MeetingTranscript(turns, speaker_bleed=late is not None)


def _key(model: CloudModel, fallback: Callable[[], str | None] | None = None) -> str:
    key = provider_keys.value(model.key) or (fallback() if fallback else None)
    if key is None:
        raise SpeechKeyRefused(f"There is no {model.provider.name} key")
    return key


def _said(model: CloudModel, unavailable: SpeechToTextUnavailable) -> str:
    name = model.provider.name
    if isinstance(unavailable, SpeechKeyRefused):
        return (
            f"Atlas couldn't hear this recording: the user's {name} key was refused or is"
            " missing. Tell them to check it in Settings › Speech."
        )
    return f"Atlas couldn't reach {name} to hear this recording. Try again in a minute."


async def _heard_words(
    hear: CloudHear, model: CloudModel, key: str, sound: Path, channel: int | None
) -> list[Json]:
    """`sound` (16 kHz mono) heard part by part, each part's words spread evenly across it."""
    with wave.open(str(sound), "rb") as track:
        pcm = track.readframes(track.getnframes())
    language = voice_language()
    words: list[Json] = []
    for start, end in await asyncio.to_thread(_parts, pcm):
        encoded = await asyncio.to_thread(_encode_audio, pcm[start:end])
        text = await hear(model, key, encoded, language=language)
        words += _spread(text.split(), start / 2 / RATE, end / 2 / RATE, channel)
    return words


def _parts(pcm: bytes) -> list[tuple[int, int]]:
    """`pcm` cut into parts of about `PART_SECONDS`, each cut at a pause; byte offsets."""
    part, within = PART_SECONDS * RATE * 2, _PAUSE_WITHIN * RATE * 2
    audio = bytearray(pcm)
    parts: list[tuple[int, int]] = []
    start = 0
    while len(audio) - start > part:
        cut = pause(audio, start + part - within, start + part)
        parts.append((start, cut))
        start = cut
    if len(audio) > start and np.frombuffer(pcm[start:], dtype=np.int16).any():
        parts.append((start, len(audio)))
    return [(a, b) for a, b in parts if np.frombuffer(pcm[a:b], dtype=np.int16).any()]


def _spread(said: list[str], start: float, end: float, channel: int | None) -> list[Json]:
    step = (end - start) / max(len(said), 1)
    return [
        {
            **({} if channel is None else {"channel": channel}),
            "start": start + index * step,
            "end": start + (index + 1) * step,
            "word": word.strip(".,!?;:\"'").casefold(),
            "punctuated_word": word,
        }
        for index, word in enumerate(said)
    ]


def _encode_audio(pcm: bytes) -> bytes:
    """`pcm` (16 kHz mono PCM16) encoded as compact 32 kbps mono MP3."""
    return cloud_speech.encode_pcm16_mp3(pcm, rate=RATE)
