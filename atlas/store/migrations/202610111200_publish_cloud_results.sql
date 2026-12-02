CREATE TABLE published_files (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL, session_id TEXT NOT NULL,
    reply_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL, media_type TEXT NOT NULL,
    size INTEGER NOT NULL CHECK(size>=0), digest TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE INDEX published_files_session ON published_files(session_id, created_at);
