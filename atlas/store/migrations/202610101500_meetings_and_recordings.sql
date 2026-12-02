-- Retain a meeting and its conversation independently of its connected calendar.
CREATE TABLE meetings (
    id TEXT PRIMARY KEY,
    connection_id TEXT,
    calendar_id TEXT,
    event_id TEXT,
    snapshot TEXT NOT NULL,
    chat_session_id TEXT UNIQUE REFERENCES sessions(id) ON DELETE SET NULL,
    UNIQUE(connection_id, calendar_id, event_id)
);
CREATE TABLE recordings (
    id TEXT PRIMARY KEY,
    meeting_id TEXT NOT NULL REFERENCES meetings(id),
    metadata TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    state TEXT NOT NULL CHECK(state IN ('pending', 'transcribing', 'ready', 'failed')),
    problem TEXT,
    turns TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX recordings_by_meeting ON recordings(meeting_id);
CREATE TABLE calendar_creates (
    request_id TEXT PRIMARY KEY,
    connection_id TEXT NOT NULL,
    params TEXT NOT NULL,
    event_id TEXT
);
