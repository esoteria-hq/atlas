-- Preserve wiki, vision and authority-classifier usage categories across historical table rebuilds.
-- SQLite can't change a CHECK constraint in place, so the table is rebuilt with every row kept.
CREATE TABLE usage_with_request_scope (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex'
        )),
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

INSERT INTO usage_with_request_scope (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id
FROM usage;
DROP TABLE usage;
ALTER TABLE usage_with_request_scope RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);

UPDATE usage SET task=(SELECT task FROM preserved_usage_categories WHERE usage_id=usage.id)
WHERE id IN (SELECT usage_id FROM preserved_usage_categories);
UPDATE usage SET session_id=(SELECT session_id FROM preserved_usage_categories WHERE usage_id=usage.id)
WHERE id IN (SELECT usage_id FROM preserved_usage_categories);
DROP TABLE preserved_usage_categories;
CREATE INDEX usage_by_task ON usage (task, created_at);
