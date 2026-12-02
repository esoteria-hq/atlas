"""Playing a voice memo over the socket, Grok Bot's way: `voice_memo.segments` cuts the memo's
words into stretches (a short first one so it starts soon, then longer ones, at most five; the
words past them aren't spoken), and `voice_memo.audio` answers one stretch's speech, made by
Deepgram's Aura-2 the first time it is asked for, costed then, and kept, so an unplayed memo costs
nothing and a replayed one nothing more
(docs/adr/2026-11-04-atlas-speaks-voice-memos-with-deepgram-aura-2.md)."""

from __future__ import annotations

import asyncio
import base64
import re
import time
from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.registry_chat import VOICE_MEMO_AUDIO, VOICE_MEMO_SEGMENTS
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.contracts.voice_memos import (
    VoiceMemoAudioParams,
    VoiceMemoAudioResult,
    VoiceMemoParams,
    VoiceMemoSegmentsResult,
)
from atlas.api.method_answers import answered_by
from atlas.api.rpc_errors import RpcError
from atlas.integrations import deepgram_speak
from atlas.integrations.deepgram_speak import SpeakFailed
from atlas.store import allowances, paid_calls, voice_memo_audio
from atlas.store.sessions import display_history, find_session
from atlas.store.usage import Usage
from atlas.tool_names import current_call
from atlas.tools.registry import SEND_TO_USER, SentMessage, parse_arguments, read_sent

if TYPE_CHECKING:
    import sqlite3

    from atlas.api.ws import RpcConnection

# Grok Bot's stretches (its renderer's Qge and Xm): the first at most 280 characters, so speech
# starts soon; each after it at most 1,500, inside Deepgram's 2,000; five in all.
FIRST_CHARACTERS = 280
LATER_CHARACTERS = 1_500
MOST_SEGMENTS = 5

_WORD = re.compile(r"\S+\s*")
# One stretch made at a time per memo stretch, so a double press pays once.
_making: dict[tuple[str, str, int, str], asyncio.Lock] = {}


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
            # A word longer than a whole stretch is cut inside it.
            cut.append(piece[:limit])
            pieces[index] = piece[limit:]
        if len(cut) == MOST_SEGMENTS:
            return cut, True
    if current.strip():
        cut.append(current.strip())
    return cut, False


async def memo_segments(
    connection: RpcConnection, params: VoiceMemoParams
) -> VoiceMemoSegmentsResult:
    cut, truncated = segments(_memo(connection.database, params).content)
    return VoiceMemoSegmentsResult(segments=cut, truncated=truncated)


async def memo_audio(
    connection: RpcConnection, params: VoiceMemoAudioParams
) -> VoiceMemoAudioResult:
    database = connection.database
    cut, _ = segments(_memo(database, params).content)
    if params.segment >= len(cut):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "The memo has no such stretch.")
    voice = config.speech_voice()
    key = (params.session_id, params.tool_call_id, params.segment, voice)
    async with _making.setdefault(key, asyncio.Lock()):
        audio = voice_memo_audio.kept(database, *key)
        if audio is None:
            audio = await _speak(database, cut[params.segment], voice, connection.accounts.clock)
            voice_memo_audio.keep(database, *key, audio, now=time.time())  # noqa: TID251 - written before the clock rule
    _making.pop(key, None)
    return VoiceMemoAudioResult(
        data=base64.b64encode(audio).decode(), media_type=deepgram_speak.MEDIA_TYPE
    )


async def _speak(
    database: sqlite3.Connection, text: str, voice: str, clock: Callable[[], datetime]
) -> bytes:
    """`text` spoken, its cost reserved before and settled after, and recorded as a side call
    (`paid_calls`) that `atlas cost` and the spend alarm read, as GenerateImage's is. A side call
    has no session, so it outlives the chat: it records the memo's length and voice, never its
    words, which go with the chat."""
    try:
        reservation = allowances.reserve(deepgram_speak.cost(text), profile=database)
    except allowances.AllowanceExceeded as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error
    traced = paid_calls.begin(
        database,
        kind="speech",
        provider="Deepgram",
        model=voice,
        words=f"{len(text):,} characters as {voice}",
        now=clock().timestamp(),
    )
    try:
        audio = await deepgram_speak.speak(text, voice)
    except SpeakFailed as failed:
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
        allowances.settle(reservation, None)
        paid_calls.cut(traced, now=clock().timestamp())
        raise
    allowances.settle(reservation, deepgram_speak.cost(text))
    paid_calls.answered(
        traced,
        made=f"{len(text):,} characters spoken as {len(audio):,} bytes of MP3",
        usage=Usage(cost_usd=deepgram_speak.cost(text)),
        now=clock().timestamp(),
    )
    return audio


def _memo(database: sqlite3.Connection, params: VoiceMemoParams) -> SentMessage:
    """The voice memo the SendToUser call names in that chat, once it was sent."""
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


VOICE_MEMO_ANSWERS = (
    answered_by(VOICE_MEMO_SEGMENTS, memo_segments),
    answered_by(VOICE_MEMO_AUDIO, memo_audio),
)
