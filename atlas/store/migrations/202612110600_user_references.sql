CREATE TABLE IF NOT EXISTS user_references (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('link', 'file', 'text')),
    title TEXT NOT NULL,
    url TEXT,
    content TEXT,
    note TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    file_name TEXT,
    file_relpath TEXT,
    bytes INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
