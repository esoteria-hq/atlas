-- The LLM wiki's quick looks and AI readings are model calls of their own (task llm_wiki). SQLite
-- can't change a CHECK in place, so the table is rebuilt with every row and its index.
CREATE TABLE usage_with_llm_wiki (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    task TEXT NOT NULL CHECK (
        task IN ('run', 'title', 'compression_summary', 'memory_review', 'your_voice', 'llm_wiki')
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

INSERT INTO usage_with_llm_wiki (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,
    reasoning_tokens, cost_usd, created_at, message_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens, output_tokens,
    reasoning_tokens, cost_usd, created_at, message_id
FROM usage;

DROP TABLE usage;
ALTER TABLE usage_with_llm_wiki RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);
