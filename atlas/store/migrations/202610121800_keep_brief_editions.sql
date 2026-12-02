CREATE TABLE briefs (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK(kind IN ('morning','pre','post')),
    occurrence TEXT NOT NULL,
    meeting_id TEXT REFERENCES meetings(id) ON DELETE CASCADE,
    starts_at TEXT,
    for_date TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    skill_id TEXT NOT NULL,
    skill_version TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    transcript_json TEXT,
    read_at REAL,
    stale INTEGER NOT NULL DEFAULT 0,
    UNIQUE(kind, occurrence)
);
CREATE INDEX briefs_meeting ON briefs(meeting_id, created_at);
CREATE TABLE brief_transcript_events (
    id TEXT PRIMARY KEY,
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    payload TEXT NOT NULL,
    handled INTEGER NOT NULL DEFAULT 0
);
