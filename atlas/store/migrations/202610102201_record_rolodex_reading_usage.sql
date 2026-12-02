-- The AI reading the Rolodex records its model calls as task `rolodex`, and they belong to no
-- session, so session_id may be null (its spending limits are summed from these rows). SQLite
-- can't change a CHECK in place: the table is made again with the same rows and ids. It runs
-- after the rebuilds for `your_voice` (202610101300) and `llm_wiki` (202610102200), so it keeps
-- their tasks too.

CREATE TABLE usage_new (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL CHECK (
        task IN (
            'run', 'title', 'compression_summary', 'memory_review', 'your_voice', 'llm_wiki',
            'rolodex'
        )
    ),
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    cache_write_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    reasoning_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    created_at REAL NOT NULL,
    message_id INTEGER
);

INSERT INTO usage_new (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,
    reasoning_tokens, cost_usd, created_at, message_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,
    reasoning_tokens, cost_usd, created_at, message_id
FROM usage;

DROP TABLE usage;

ALTER TABLE usage_new RENAME TO usage;

CREATE INDEX usage_by_session ON usage (session_id, id);

CREATE INDEX usage_by_task ON usage (task, created_at);
