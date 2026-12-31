"""Playing a voice memo over the socket: built-in local Kokoro-82M ONNX by default, an optional
local OpenAI-compatible TTS server (such as Voicebox or Qwen3-TTS), or cloud Deepgram Aura-2.

See docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md."""

from __future__ import annotations

import asyncio
import base64
import re
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from atlas import config_voice
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.voice_memos import (
    VoiceMemoAudioParams,
    VoiceMemoAudioResult,
    VoiceMemoParams,
    VoiceMemoSegmentsResult,
    VoiceReadAloudParams,
    VoiceReadAloudResult,
)
from atlas.api.method_answers import rpc
from atlas.api.rpc_errors import RpcError
from atlas.integrations import deepgram_speak
from atlas.local_tts import LocalTtsDownloads
from atlas.store import allowances, paid_calls, voice_memo_audio
from atlas.store.sessions import display_history, find_session
from atlas.store.usage import Usage
from atlas.tool_names import current_call
from atlas.tools.registry import SEND_TO_USER, SentMessage, parse_arguments, read_sent
from atlas.tts_models import DeepgramTtsChoice, LocalTtsChoice, TtsChoice
from atlas.voice.speak import (
    SpeakUnavailable,
    cache_voice_key,
    media_type_of,
    speak_stretch,
    trace_provider,
)

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection

# The stretches: the first at most 280 characters, so speech starts soon; each after it at most
# 1,500, inside Deepgram's 2,000; five in all.
FIRST_CHARACTERS = 280
LATER_CHARACTERS = 1_500
MOST_SEGMENTS = 5

# The local voice makes speech only a little faster than it plays on a busy computer, so the same
# words are cut finer for it: about a sentence first, then each stretch at most 1.4 times the one
# before (or 100 characters), so it is made while that one plays.
LOCAL_FIRST_CHARACTERS = 120
LOCAL_NEXT_CHARACTERS = 100
LOCAL_LATER_CHARACTERS = 450

_WORD = re.compile(r"\S+\s*")
_SAID = re.compile(r"[A-Za-z0-9]")
_SPACE = re.compile(r"\s+")
_PAUSE = re.compile(r"[,;:—][\"')\]”’]*\s+")
_SENTENCE_END = re.compile(r"(\S*[^\s.!?…])[.!?…]+[\"')\]”’]*\s+")
# "Dr. Patel", "e.g. this", "J. Smith" and "2. Call Sam" go on past their full stop.
_NO_SENTENCE_END = re.compile(
    r"[\"'(\[“‘]*(?:mr|mrs|ms|dr|st|vs|etc|no|e\.g|i\.e|a\.m|p\.m|[a-z]|\d{1,2})", re.IGNORECASE
)


@dataclass
class _InFlight:
    lock: asyncio.Lock
    waiters: int = 0


_making: dict[tuple[str, str, int, str], _InFlight] = {}


@asynccontextmanager
async def _making_lock(key: tuple[str, str, int, str]) -> AsyncGenerator[None]:
    entry = _making.get(key)
    if entry is None:
        entry = _InFlight(asyncio.Lock())
        _making[key] = entry
    entry.waiters += 1
    try:
        async with entry.lock:
            yield
    finally:
        entry.waiters -= 1
        if entry.waiters == 0:
            _making.pop(key, None)


def segments(text: str) -> tuple[list[str], bool]:
    """`text` cut between words into stretches, and whether words were left past the last."""
    cut: list[str] = []
    current = ""
    pieces = _WORD.findall(text.strip())
    index = 0
    while index < len(pieces):
        limit = FIRST_CHARACTERS if not cut else LATER_CHARACTERS
        piece = pieces[index]
        if len(current + piece.rstrip()) <= limit:
            current += piece
            index += 1
            continue
        if current:
            cut.append(current.strip())
            current = ""
        else:
            cut.append(piece[:limit])
            pieces[index] = piece[limit:]
        if len(cut) == MOST_SEGMENTS:
            return cut, True
    if current.strip():
        cut.append(current.strip())
    return cut, False


def stretches(text: str, choice: TtsChoice, downloads: LocalTtsDownloads) -> tuple[list[str], bool]:
    """The stretches `choice` speaks `text` in, and whether words were left past the last. The
    earlier local weights make speech slower than it plays, so finer ones would only add pauses."""
    cut, truncated = segments(text)
    if isinstance(choice, LocalTtsChoice) and not downloads.began_on_earlier_weights(choice.model):
        cut = _finer(" ".join(cut))
    return cut, truncated


def _finer(text: str) -> list[str]:
    """`text` in stretches for the local voice, none of them without a word it can say: it
    refuses those, and the listener would hear the reply stop there."""
    cut: list[str] = []
    limit = LOCAL_FIRST_CHARACTERS
    while said := _SAID.search(text):
        if len(text) <= said.start() + limit:
            return [*cut, text]
        at = _cut_at(text, said.start(), limit)
        cut.append(text[:at].strip())
        text = text[at:].strip()
        limit = min(LOCAL_LATER_CHARACTERS, max(LOCAL_NEXT_CHARACTERS, len(cut[-1]) * 7 // 5))
    return [*cut[:-1], f"{cut[-1]} {text}".strip()] if cut else [text] if text else []


def _cut_at(text: str, start: int, limit: int) -> int:
    """Where to cut `text`, at most `limit` past `start`: after the last sentence that ends past
    three fifths of it, else at the last pause there, else between words, else in a long word."""
    most, least = start + limit, start + limit * 3 // 5
    sentences = (
        found
        for found in _SENTENCE_END.finditer(text, start, most + 1)
        if not _NO_SENTENCE_END.fullmatch(found[1])
    )
    for breaks, past in (
        (sentences, least),
        (_PAUSE.finditer(text, start, most + 1), least),
        (_SPACE.finditer(text, start, most + 1), start),
    ):
        ends = [found.end() for found in breaks if found.end() > past]
        if ends:
            return ends[-1]
    return most


async def memo_segments(
    connection: RpcConnection, params: VoiceMemoParams
) -> VoiceMemoSegmentsResult:
    choice = config_voice.tts_choice()
    memo = _memo(connection.database, params)
    cut, truncated = stretches(memo.content, choice, connection.accounts.tts_downloads)
    if isinstance(choice, LocalTtsChoice):
        connection.accounts.tts_downloads.prefetch(choice.model)
    return VoiceMemoSegmentsResult(segments=cut, truncated=truncated)


async def memo_audio(
    connection: RpcConnection, params: VoiceMemoAudioParams
) -> VoiceMemoAudioResult:
    database = connection.database
    choice = config_voice.tts_choice()
    memo = _memo(database, params)
    cut, _ = stretches(memo.content, choice, connection.accounts.tts_downloads)
    if params.segment >= len(cut):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "The memo has no such stretch.")
    cache_key = cache_voice_key(choice, cut[params.segment])
    key = (params.session_id, params.tool_call_id, params.segment, cache_key)
    async with _making_lock(key):
        audio = voice_memo_audio.kept(database, *key)
        if audio is None:
            audio, media_type = await _speak(
                database,
                cut[params.segment],
                choice,
                connection.accounts.tts_downloads,
                connection.accounts.clock,
            )
            voice_memo_audio.keep(database, *key, audio, now=connection.now())
        else:
            media_type = media_type_of(audio)
    return VoiceMemoAudioResult(data=base64.b64encode(audio).decode(), media_type=media_type)


async def _speak(
    database: sqlite3.Connection,
    text: str,
    choice: TtsChoice,
    downloads: LocalTtsDownloads,
    clock: Callable[[], datetime],
) -> tuple[bytes, str]:
    reservation = None
    if isinstance(choice, DeepgramTtsChoice):
        try:
            reservation = allowances.reserve(
                deepgram_speak.cost(text), profile=allowances.of_profile(database, clock)
            )
        except allowances.AllowanceExceeded as error:
            raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    provider_name, model_name = trace_provider(choice)
    traced = paid_calls.begin(
        database,
        kind="speech",
        provider=provider_name,
        model=model_name,
        words=f"{len(text):,} characters as {choice.voice}",
        now=clock().timestamp(),
    )
    try:
        spoken = await speak_stretch(text, choice, downloads=downloads)
    except SpeakUnavailable as failed:
        if reservation is not None:
            allowances.settle(reservation, None if failed.billed else 0.0)
        paid_calls.failed(
            traced,
            status=failed.status,
            message=failed.detail,
            cost_usd=0.0,
            now=clock().timestamp(),
        )
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(failed)) from failed
    except BaseException:
        if reservation is not None:
            allowances.settle(reservation, None)
        paid_calls.cut(traced, now=clock().timestamp())
        raise
    if reservation is not None:
        allowances.settle(reservation, spoken.cost_usd)
    kind_label = "WAV" if spoken.media_type == "audio/wav" else "MP3"
    paid_calls.answered(
        traced,
        made=f"{len(text):,} characters spoken as {len(spoken.data):,} bytes of {kind_label}",
        usage=Usage(cost_usd=spoken.cost_usd),
        now=clock().timestamp(),
    )
    return spoken.data, spoken.media_type


def _memo(database: sqlite3.Connection, params: VoiceMemoParams) -> SentMessage:
    if find_session(database, params.session_id) is None:
        raise RpcError(RpcErrorCode.SESSION_NOT_FOUND, "No such chat.")
    history = display_history(database, params.session_id)
    sent = any(
        message.role == "tool"
        and message.tool_call_id == params.tool_call_id
        and '"sent": true' in message.content
        for message in history
    )
    for message in history:
        for call in message.tool_calls:
            if call.call_id != params.tool_call_id:
                continue
            name, arguments = current_call(call.name, call.arguments)
            memo = read_sent(parse_arguments(arguments) or {}) if name == SEND_TO_USER else None
            if sent and isinstance(memo, SentMessage) and memo.voice_memo:
                return memo
    raise RpcError(RpcErrorCode.INVALID_PARAMS, "No voice memo was sent there.")


async def read_aloud(
    connection: RpcConnection, params: VoiceReadAloudParams
) -> VoiceReadAloudResult:
    cleaned = params.text.strip()
    if not cleaned:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Nothing to read aloud.")
    choice = config_voice.tts_choice()
    cut, truncated = stretches(cleaned, choice, connection.accounts.tts_downloads)
    if params.segment >= len(cut):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "No such speech stretch.")
    if isinstance(choice, LocalTtsChoice):
        connection.accounts.tts_downloads.prefetch(choice.model)
    audio, media_type = await _speak(
        connection.database,
        cut[params.segment],
        choice,
        connection.accounts.tts_downloads,
        connection.accounts.clock,
    )
    return VoiceReadAloudResult(
        data=base64.b64encode(audio).decode(),
        media_type=media_type,
        segment=params.segment,
        total_segments=len(cut),
        truncated=truncated,
    )


VOICE_MEMO_ANSWERS = (
    rpc(
        "voice_memo.segments",
        memo_segments,
        (
            "The stretches a voice memo Atlas sent is spoken in, in order, and whether words"
            " past the last are left unspoken. Refused (invalid params) for a call that sent no"
            " memo."
        ),
    ),
    rpc(
        "voice_memo.audio",
        memo_audio,
        (
            "One stretch of a voice memo, spoken: made by Atlas's voice the first time it is"
            " asked for and kept, so playing it again costs nothing. Refused (unavailable) when"
            " the voice can't speak it now, with why."
        ),
    ),
    rpc(
        "voice.read_aloud",
        read_aloud,
        (
            "Synthesize one stretch of an assistant reply using Atlas's configured TTS voice."
            " Refused (unavailable) when speech isn't available now, with why."
        ),
    ),
)
