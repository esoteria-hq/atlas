-- Adds `ambient_decision` to usage's task CHECK so LLM-backed ambient decision calls
-- (`atlas/api/llm_decider.py`) record their token usage beside other side calls.

CREATE TABLE usage_with_ambient_decision (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'task_checkpoint', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex',
            'routine_reading', 'app_act_reading', 'draft_revising', 'routine_filter', 'routine_rewrite', 'auto_review',
            'memory_upkeep', 'skill_review', 'write_up', 'coding_job', 'lessons_review', 'ambient_decision'
        )),
    model TEXT NOT NULL,
    input_tokens INTEGER NOT NULL,
    cached_tokens INTEGER NOT NULL,
    cache_write_tokens INTEGER NOT NULL,
    output_tokens INTEGER NOT NULL,
    reasoning_tokens INTEGER NOT NULL,
    cost_usd REAL NOT NULL,
    created_at REAL NOT NULL,
    message_id INTEGER,
    call_id TEXT
);

INSERT INTO usage_with_ambient_decision (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
FROM usage;
DROP TABLE usage;
ALTER TABLE usage_with_ambient_decision RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);
CREATE INDEX usage_by_task ON usage (task, created_at);
