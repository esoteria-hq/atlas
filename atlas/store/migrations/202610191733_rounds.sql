-- A round is its own trigger, so its session's source may be `round`. SQLite changes a CHECK only
-- by rebuilding the table; every column keeps its place, since `sessions.Session` reads them in
-- order, and the index on it is made again.
CREATE TABLE sessions_rebuilt (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('chat', 'compose', 'job', 'event', 'round')),
    title TEXT,
    title_source TEXT CHECK (title_source IN ('derived', 'llm', 'rep')),
    system_prompt_hash TEXT REFERENCES frozen_texts (hash),
    -- The pinned tools[] JSON array, so a session resends identical tool bytes.
    tools_hash TEXT REFERENCES frozen_texts (hash),
    model TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    end_reason TEXT,
    last_activity_at REAL NOT NULL,
    message_count INTEGER NOT NULL DEFAULT 0,
    tool_call_count INTEGER NOT NULL DEFAULT 0,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0,
    instructions TEXT,
    tool_catalog_hash TEXT REFERENCES frozen_texts (hash),
    prompt_version TEXT,
    surface TEXT
);
INSERT INTO sessions_rebuilt SELECT * FROM sessions;
DROP TABLE sessions;
ALTER TABLE sessions_rebuilt RENAME TO sessions;
CREATE INDEX sessions_by_activity ON sessions (source, last_activity_at);

-- Each round Atlas did, one per slot of the rep's day (`occurrence`, the slot's moment), with
-- the note it left for the next round.
CREATE TABLE rounds (
    occurrence TEXT PRIMARY KEY,
    slot_at REAL NOT NULL,
    task_id TEXT REFERENCES tasks (id) ON DELETE SET NULL,
    started_at REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    noted_at REAL
);
CREATE INDEX rounds_by_slot ON rounds (slot_at);
