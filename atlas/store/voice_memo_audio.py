"""The speech of each voice memo stretch once it has been made, by the chat, the SendToUser call
that sent the memo, the stretch's number and the voice that spoke it: playing it again reads it
here. A memo whose stretch was made twice at once keeps the first."""

import sqlite3

from atlas.store.db import transaction


def kept(
    database: sqlite3.Connection, session_id: str, tool_call_id: str, segment: int, voice: str
) -> bytes | None:
    row = database.execute(
        "SELECT audio FROM voice_memo_audio "
        "WHERE session_id=? AND tool_call_id=? AND segment=? AND voice=?",
        (session_id, tool_call_id, segment, voice),
    ).fetchone()
    return bytes(row[0]) if row else None


def keep(
    database: sqlite3.Connection,
    session_id: str,
    tool_call_id: str,
    segment: int,
    voice: str,
    audio: bytes,
    *,
    now: float,
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO voice_memo_audio(session_id,tool_call_id,segment,voice,audio,made_at) "
            "VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (session_id, tool_call_id, segment, voice, audio, now),
        )
