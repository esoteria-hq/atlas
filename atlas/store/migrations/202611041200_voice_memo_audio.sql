-- Each stretch of a voice memo's speech, kept once it is made, by the SendToUser call that sent
-- the memo and the voice that spoke it, so playing it again costs nothing; gone with its chat
-- (atlas/store/voice_memo_audio.py).
CREATE TABLE voice_memo_audio (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    segment INTEGER NOT NULL CHECK(segment >= 0),
    voice TEXT NOT NULL,
    audio BLOB NOT NULL,
    made_at REAL NOT NULL,
    PRIMARY KEY(session_id, tool_call_id, segment, voice)
);
