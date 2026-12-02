-- Record the short side readings (a routine sentence, a Compose app act, a draft revision) under
-- their own tasks. SQLite can't change a CHECK constraint in place, so the table is rebuilt with
-- every row kept and every earlier task still allowed.
CREATE TABLE usage_with_side_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'task_checkpoint', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex',
            'routine_reading', 'app_act_reading', 'draft_revising'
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

INSERT INTO usage_with_side_readings (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id
FROM usage;
DROP TABLE usage;
ALTER TABLE usage_with_side_readings RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);
CREATE INDEX usage_by_task ON usage (task,created_at);
