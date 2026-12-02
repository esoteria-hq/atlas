-- Sessions and their messages: the chat history Atlas owns (docs/adr/2026-10-09-atlas-owns-chat-history.md).
-- Times are Unix seconds (REAL). JSON columns hold UTF-8 JSON text.

-- Text sent to the model byte for byte, stored once under the SHA-256 of its UTF-8 bytes:
-- frozen system prompts and pinned tool lists.
CREATE TABLE frozen_texts (
    hash TEXT PRIMARY KEY,
    text TEXT NOT NULL
);

-- A row appears when a session's first message arrives, never at session.create.
CREATE TABLE sessions (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL CHECK (source IN ('chat', 'compose', 'job', 'event')),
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
    cost_usd REAL NOT NULL DEFAULT 0
);

CREATE INDEX sessions_by_activity ON sessions (source, last_activity_at);

-- Ordered by id. Edit and regenerate clear `active` (rows are never hard-deleted); compression
-- sets `compacted` on the rows it summarized, which stay searchable and visible.
CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    -- What the rep wrote, what Atlas said, or the tool's result.
    content TEXT NOT NULL,
    -- The exact text sent to the model instead of content, when it differs.
    api_content TEXT,
    -- Assistant: JSON [{"call_id", "name", "arguments"}].
    tool_calls TEXT,
    -- Tool: the call this result answers.
    tool_call_id TEXT,
    tool_name TEXT,
    -- Assistant: JSON list of the model's encrypted reasoning items, resent before its text.
    reasoning_items TEXT,
    active INTEGER NOT NULL DEFAULT 1,
    compacted INTEGER NOT NULL DEFAULT 0,
    -- JSON object of display hints, e.g. {"interrupted": true}.
    display_metadata TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX messages_by_session ON messages (session_id, active, id);
