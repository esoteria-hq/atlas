CREATE TABLE compaction_attempts (
    boundary TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL,
    model TEXT NOT NULL,
    before_tokens INTEGER NOT NULL,
    after_tokens INTEGER,
    updated_at REAL NOT NULL
);
