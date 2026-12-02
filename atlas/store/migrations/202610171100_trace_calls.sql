-- Each model call exactly as sent and what came back, under its run (GLOSSARY: Trace). A call's
-- request keeps its texts (instructions, each input item, the tools) as fingerprints into
-- trace_texts, so the history resent on every call is stored once. Texts belong to Traces alone:
-- prompt rebuilds and migrations never delete them; a text goes when no call points to it.
CREATE TABLE trace_texts (
    fingerprint TEXT PRIMARY KEY,
    text TEXT NOT NULL
);
CREATE TABLE trace_calls (
    id TEXT PRIMARY KEY,
    run_id TEXT REFERENCES runs(id) ON DELETE CASCADE,
    -- The usage kind its caller recorded it as (`store.usage.Task`); NULL until it does.
    kind TEXT,
    message_id INTEGER,
    model TEXT NOT NULL,
    request TEXT NOT NULL,
    output TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('going', 'answered', 'failed', 'cut')),
    error_status INTEGER,
    error_code TEXT,
    error_message TEXT,
    started_at REAL NOT NULL,
    first_token_at REAL,
    ended_at REAL,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
);
CREATE INDEX trace_calls_by_run ON trace_calls(run_id, started_at);
-- The traced call a usage row records.
ALTER TABLE usage ADD COLUMN call_id TEXT;
-- Which texts each call's request names, so a text no call names any more can go.
CREATE TABLE trace_call_texts (
    call_id TEXT NOT NULL REFERENCES trace_calls(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    PRIMARY KEY (call_id, fingerprint)
) WITHOUT ROWID;
CREATE INDEX trace_call_texts_by_text ON trace_call_texts(fingerprint);
