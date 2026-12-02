-- The desktop's timings (`desktop.beats`), each joined to its session's run in the Trace that
-- covers it; they go with their session and with every Trace.
CREATE TABLE desktop_beats (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    at REAL NOT NULL,
    session_id TEXT,
    detail TEXT NOT NULL
);
CREATE INDEX desktop_beats_by_session ON desktop_beats(session_id, at);
CREATE INDEX desktop_beats_by_time ON desktop_beats(at);
