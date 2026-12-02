-- Dictate takes: what was said, where the text went, how long it took.
CREATE TABLE takes (
    id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    app TEXT,
    text TEXT NOT NULL,
    outcome TEXT,
    audio_ms INTEGER NOT NULL,
    finish_ms INTEGER NOT NULL
);
CREATE INDEX takes_started_at ON takes (started_at);
