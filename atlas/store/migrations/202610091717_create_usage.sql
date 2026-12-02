-- What each model call used and cost, by task. The session's counters (sessions.input_tokens
-- through sessions.cost_usd) are the sum of its rows here.
-- Input splits three ways that add up to everything sent: input_tokens were neither read from
-- nor written to the prompt cache, cached_tokens were read from it, cache_write_tokens were
-- written to it. output_tokens counts every generated token, reasoning_tokens among them.
-- No foreign key on session_id: spend stays on the books after the rep deletes the session.
CREATE TABLE usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    task TEXT NOT NULL CHECK (task IN ('run', 'title', 'compression_summary', 'memory_review')),
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    cache_write_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    reasoning_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    created_at REAL NOT NULL
);

CREATE INDEX usage_by_session ON usage (session_id, id);
