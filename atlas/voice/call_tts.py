"""Low-latency streaming text-to-speech for live voice calls: turns streamed LLM text deltas into
spoken clauses and yields 24 kHz mono Int16 PCM frames from Kokoro-82M ONNX (free local default),
an optional local OpenAI-compatible TTS server, or Deepgram Aura-2."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from dataclasses import dataclass

from atlas import local_tts, provider_keys
from atlas.integrations import deepgram_speak, tts_server
from atlas.integrations.deepgram_speak import SpeakFailed
from atlas.integrations.tts_server import TtsServerFailed
from atlas.local_tts import LocalTtsDownloads, LocalTtsUnavailable
from atlas.tts_models import (
    SERVER_KEY_NAME,
    DeepgramTtsChoice,
    LocalTtsChoice,
    ServerTtsChoice,
    TtsChoice,
)
from atlas.voice.speak import SpeakUnavailable

CALL_TTS_SAMPLE_RATE = 24_000
CALL_PCM_BYTES_PER_MS = CALL_TTS_SAMPLE_RATE * 2 // 1000  # 48 bytes / ms (24 kHz Int16 mono)

# Flush quickly on sentence boundaries, and also on clause boundaries once enough words buffered.
_MIN_SENTENCE_CHARS = 12
_MIN_CLAUSE_CHARS = 40
_MAX_CLAUSE_CHARS = 220
_DEFAULT_MS_PER_WORD = 350

_MARKDOWN_LINK = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_CODE_FENCE = re.compile(r"```[\s\S]*?```")
_INLINE_CODE = re.compile(r"`([^`]*)`")
_DECORATION = re.compile(r"(?<!\w)_+|_+(?!\w)|[*~#>]+")
_MULTISPACE = re.compile(r"\s+")
_SENTENCE_BREAK = re.compile(r"(?<=[.!?])\s+|\n+")
_CLAUSE_BREAK = re.compile(r"(?<=[,;:])\s+")
_WORD_RE = re.compile(r"\S+")


def clean_for_speech(text: str) -> str:
    """Strip light Markdown formatting so TTS reads natural spoken prose."""
    cleaned = _CODE_FENCE.sub(" ", text)
    cleaned = _MARKDOWN_LINK.sub(r"\1", cleaned)
    cleaned = _INLINE_CODE.sub(r"\1", cleaned)
    cleaned = _DECORATION.sub("", cleaned)
    return _MULTISPACE.sub(" ", cleaned).strip()


def split_heard_remainder(text: str, heard_ms: int, total_ms: int = 0) -> tuple[str, str]:
    """Split an interrupted assistant utterance into `(heard_text, unheard_remainder)` on word
    boundaries using elapsed playback ratio (or 350 ms/word when `total_ms` is unknown)."""
    words = _WORD_RE.findall(text.strip())
    if not words or heard_ms <= 0:
        return "", text.strip()
    if total_ms > 0:
        ratio = min(1.0, max(0.0, heard_ms / total_ms))
        heard_words = int(round(ratio * len(words)))
    else:
        heard_words = min(len(words), max(1, heard_ms // _DEFAULT_MS_PER_WORD))
    heard = " ".join(words[:heard_words]).strip()
    unheard = " ".join(words[heard_words:]).strip()
    return heard, unheard


class ClauseBuffer:
    """Incrementally cuts streamed LLM text deltas into speakable clauses so audio begins on the
    first finished sentence instead of waiting for the full LLM reply."""

    def __init__(self) -> None:
        self._buf = ""

    def push(self, delta: str) -> list[str]:
        if not delta:
            return []
        self._buf += delta
        emitted: list[str] = []
        while True:
            cut = self._next_cut()
            if cut is None:
                break
            head = clean_for_speech(self._buf[:cut])
            self._buf = self._buf[cut:].lstrip()
            if head:
                emitted.append(head)
        return emitted

    def flush(self) -> str | None:
        tail = clean_for_speech(self._buf)
        self._buf = ""
        return tail or None

    def _next_cut(self) -> int | None:
        buf = self._buf
        if len(buf) < _MIN_SENTENCE_CHARS:
            return None
        match = _SENTENCE_BREAK.search(buf)
        if match and match.start() >= _MIN_SENTENCE_CHARS:
            return match.end()
        if len(buf) >= _MIN_CLAUSE_CHARS:
            clause = _CLAUSE_BREAK.search(buf)
            if clause and clause.start() >= _MIN_CLAUSE_CHARS:
                return clause.end()
        if len(buf) >= _MAX_CLAUSE_CHARS:
            space = buf.rfind(" ", _MIN_CLAUSE_CHARS, _MAX_CLAUSE_CHARS)
            return (space + 1) if space > 0 else _MAX_CLAUSE_CHARS
        return None


@dataclass(frozen=True)
class CallTtsConfig:
    """Resolved TTS configuration for one live voice call."""

    choice: TtsChoice
    speed: float = 1.0


async def _speak_local(
    cleaned: str, choice: LocalTtsChoice, speed: float, downloads: LocalTtsDownloads
) -> AsyncIterator[bytes]:
    try:
        async for chunk in local_tts.speak_pcm_stream(
            cleaned, choice.voice, choice.model, downloads, speed=speed
        ):
            yield chunk
    except LocalTtsUnavailable as error:
        raise SpeakUnavailable(str(error), detail=str(error)) from error


async def _speak_server(
    cleaned: str, choice: ServerTtsChoice, speed: float
) -> AsyncIterator[bytes]:
    req = tts_server.TtsServerStreamRequest(
        address=choice.address,
        model=choice.model,
        voice=choice.voice,
        key=provider_keys.value(SERVER_KEY_NAME),
        speed=speed,
    )
    try:
        async for chunk in tts_server.speak_pcm_stream(cleaned, req):
            yield chunk
    except TtsServerFailed as error:
        raise SpeakUnavailable(str(error), status=error.status, detail=error.detail) from error


async def _speak_deepgram(cleaned: str, choice: DeepgramTtsChoice) -> AsyncIterator[bytes]:
    try:
        async for chunk in deepgram_speak.speak_pcm_stream(
            cleaned, choice.voice, sample_rate=CALL_TTS_SAMPLE_RATE
        ):
            yield chunk
    except SpeakFailed as error:
        raise SpeakUnavailable(
            str(error), billed=error.billed, status=error.status, detail=error.detail
        ) from error


async def _speak_clause_pcm(
    text: str,
    config: CallTtsConfig,
    *,
    downloads: LocalTtsDownloads,
) -> AsyncIterator[bytes]:
    """Stream 24 kHz mono Int16 PCM bytes for one spoken clause using `config.choice`."""
    cleaned = clean_for_speech(text)
    if not cleaned:
        return
    match config.choice:
        case LocalTtsChoice():
            stream = _speak_local(cleaned, config.choice, config.speed, downloads)
        case ServerTtsChoice():
            stream = _speak_server(cleaned, config.choice, config.speed)
        case DeepgramTtsChoice():
            stream = _speak_deepgram(cleaned, config.choice)
    async for chunk in stream:
        yield chunk


async def stream_speech_pcm(
    deltas: AsyncIterator[str],
    config: CallTtsConfig,
    *,
    downloads: LocalTtsDownloads,
) -> AsyncIterator[bytes]:
    """Stream 24 kHz mono Int16 PCM frames as text deltas arrive from the voice model."""
    clauses = ClauseBuffer()
    async for delta in deltas:
        for clause in clauses.push(delta):
            async for pcm in _speak_clause_pcm(clause, config, downloads=downloads):
                yield pcm
    if tail := clauses.flush():
        async for pcm in _speak_clause_pcm(tail, config, downloads=downloads):
            yield pcm
