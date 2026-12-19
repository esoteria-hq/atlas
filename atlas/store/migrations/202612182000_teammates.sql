CREATE TABLE teammates (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    avatar_color TEXT NOT NULL DEFAULT 'ink',
    avatar_shape TEXT NOT NULL DEFAULT 'circle',
    is_primary INTEGER NOT NULL DEFAULT 0,
    hidden INTEGER NOT NULL DEFAULT 0,
    pinned INTEGER NOT NULL DEFAULT 0,
    session_id TEXT NOT NULL UNIQUE REFERENCES sessions(id),
    model_override TEXT,
    effort_override TEXT,
    created_by_teammate_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_teammates_active ON teammates(deleted, is_primary DESC, pinned DESC, created_at ASC);

CREATE TABLE teammate_memories (
    id TEXT PRIMARY KEY,
    teammate_id TEXT NOT NULL REFERENCES teammates(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('profile', 'journal')),
    fact TEXT NOT NULL,
    learned_at REAL NOT NULL,
    source_session_id TEXT,
    deleted INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_teammate_memories_lookup ON teammate_memories(teammate_id, deleted, kind, learned_at DESC);

ALTER TABLE routines ADD COLUMN teammate_id TEXT REFERENCES teammates(id) ON DELETE SET NULL;
ALTER TABLE messages ADD COLUMN handoff_json TEXT;
