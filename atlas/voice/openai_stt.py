"""OpenAI audio transcription fallback (`gpt-4o-mini-transcribe`) for live Dictate/Compose,
meetings, and audio files when local speech is unavailable (such as Windows)."""

import asyncio
import io
import logging
import wave
from collections.abc import AsyncIterable, Callable, Sequence
from pathlib import Path
from typing import Any, cast

import httpx

from atlas import config
from atlas.integrations.deepgram import ListenFailed, Transcript, Turn
from atlas.listened import Listening
from atlas.voice.meeting_stt import MeetingTranscript
from atlas.voice.stt import OnChecked, OnPartial, SpeechToTextUnavailable

TRANSCRIPTIONS_URL = "https://api.openai.com/v1/audio/transcriptions"
MODEL = "gpt-4o-mini-transcribe"
_SAMPLE_RATE = 16_000
_CHANNELS = 1
_SAMPLE_WIDTH = 2
_MAX_AUDIO_BYTES = 24 * 1024 * 1024

logger = logging.getLogger(__name__)


def _pcm16_to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(_CHANNELS)
        wav.setsampwidth(_SAMPLE_WIDTH)
        wav.setframerate(_SAMPLE_RATE)
        wav.writeframes(pcm)
    return buf.getvalue()


async def _transcribe_bytes(
    *,
    api_key: str,
    filename: str,
    content: bytes,
    content_type: str,
    language: str,
    url: str,
    http: httpx.AsyncClient | None,
) -> str:
    if not api_key:
        raise SpeechToTextUnavailable("OpenAI API key is not configured for transcription.")
    headers = {"Authorization": f"Bearer {api_key}"}
    data = {"model": MODEL, "language": language}
    files = {"file": (filename, content, content_type)}
    if http is not None:
        response = await http.post(url, headers=headers, data=data, files=files)
    else:
        async with httpx.AsyncClient(timeout=httpx.Timeout(120.0, connect=10.0)) as client:
            response = await client.post(url, headers=headers, data=data, files=files)
    if response.status_code >= 400:
        logger.warning("OpenAI transcription failed with status %s", response.status_code)
        raise SpeechToTextUnavailable(f"OpenAI transcription failed (HTTP {response.status_code}).")
    payload: object = response.json()
    text = cast(dict[str, object], payload).get("text") if isinstance(payload, dict) else None
    return text.strip() if isinstance(text, str) else ""


class _OpenAIStream:
    def __init__(
        self,
        *,
        api_key: str,
        language: str,
        url: str,
        http: httpx.AsyncClient | None,
    ) -> None:
        self._api_key = api_key
        self._language = language
        self._url = url
        self._http = http
        self._chunks = bytearray()
        self._closed = False

    async def send(self, audio: bytes) -> None:
        if self._closed or not audio:
            return
        if len(self._chunks) + len(audio) <= _MAX_AUDIO_BYTES:
            self._chunks.extend(audio)

    async def finish(self) -> str:
        self._closed = True
        if not self._chunks:
            return ""
        wav = _pcm16_to_wav(bytes(self._chunks))
        try:
            return await _transcribe_bytes(
                api_key=self._api_key,
                filename="speech.wav",
                content=wav,
                content_type="audio/wav",
                language=self._language,
                url=self._url,
                http=self._http,
            )
        except httpx.HTTPError as error:
            raise SpeechToTextUnavailable(
                f"OpenAI transcription could not be reached: {error}"
            ) from error

    async def close(self) -> None:
        self._closed = True
        self._chunks.clear()


class OpenAIStt:
    def __init__(
        self,
        *,
        api_key_provider: Callable[[], str | None],
        language: str = "en",
        url: str = TRANSCRIPTIONS_URL,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key_provider = api_key_provider
        self._language = language
        self._url = url
        self._http = http

    async def open(
        self,
        on_partial: OnPartial | None = None,
        *,
        on_checked: OnChecked | None = None,
        kind: Listening = "dictation",
        take_id: str | None = None,
    ) -> _OpenAIStream:
        _ = (on_partial, on_checked, kind, take_id)
        key = self._api_key_provider()
        if not key:
            raise SpeechToTextUnavailable("OpenAI API key is not configured for speech.")
        return _OpenAIStream(api_key=key, language=self._language, url=self._url, http=self._http)


class OpenAIMeetings:
    def __init__(
        self,
        *,
        api_key_provider: Callable[[], str | None],
        url: str = TRANSCRIPTIONS_URL,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key_provider = api_key_provider
        self._url = url
        self._http = http

    async def transcribe(
        self,
        audio: Path,
        speakers: list[dict[str, Any]],
        asides: list[dict[str, Any]],
        *,
        keyterms: Sequence[str] = (),
    ) -> MeetingTranscript:
        _ = (speakers, asides, keyterms)
        key = self._api_key_provider()
        if not key:
            raise ListenFailed("OpenAI API key is not configured for meeting transcription.")
        content = await asyncio.to_thread(audio.read_bytes)
        settings = config.speech_to_text()
        try:
            text = await _transcribe_bytes(
                api_key=key,
                filename=audio.name,
                content=content,
                content_type="application/octet-stream",
                language=settings.language,
                url=self._url,
                http=self._http,
            )
        except (SpeechToTextUnavailable, httpx.HTTPError) as error:
            raise ListenFailed(str(error)) from error
        turns = [{"at_sec": 0.0, "speaker": "Speaker 1", "text": text}] if text else []
        return MeetingTranscript(turns=turns)


class OpenAIAudioFiles:
    def __init__(
        self,
        *,
        api_key_provider: Callable[[], str | None],
        url: str = TRANSCRIPTIONS_URL,
        http: httpx.AsyncClient | None = None,
    ) -> None:
        self._api_key_provider = api_key_provider
        self._url = url
        self._http = http

    async def transcribe(
        self,
        audio: AsyncIterable[bytes],
        media_type: str,
        *,
        about: str | None = None,
    ) -> Transcript:
        _ = about
        key = self._api_key_provider()
        if not key:
            raise ListenFailed("OpenAI API key is not configured for audio transcription.")
        collected = bytearray()
        async for chunk in audio:
            collected.extend(chunk)
        raw = bytes(collected)
        settings = config.speech_to_text()
        try:
            text = await _transcribe_bytes(
                api_key=key,
                filename="audio.bin",
                content=raw,
                content_type=media_type or "application/octet-stream",
                language=settings.language,
                url=self._url,
                http=self._http,
            )
        except (SpeechToTextUnavailable, httpx.HTTPError) as error:
            raise ListenFailed(str(error)) from error
        turns = (Turn(0.0, "Speaker 1", text),) if text else ()
        return Transcript(turns=turns, seconds=0.0)
