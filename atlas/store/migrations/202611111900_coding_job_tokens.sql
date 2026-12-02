-- A coding job's tokens for the model relay (atlas/store/coding_job_tokens.py): only each token's
-- SHA-256, the job it was minted for and the task that launched the job, whose spending its model
-- calls count against, until the job's end revokes it. And `coding_job`, the model calls Atlas's
-- coding agent makes through the relay, among usage's tasks: SQLite can't change a CHECK in place,
-- so usage is rebuilt as 202611072000_usage_for_write_ups.sql left it, every column, row and index
-- kept, with the one value added.

CREATE TABLE coding_job_tokens (
    token_sha256 TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    revoked_at REAL
);
CREATE INDEX coding_job_tokens_by_job ON coding_job_tokens (job_id);
CREATE INDEX coding_job_tokens_by_task ON coding_job_tokens (task_id);

CREATE TABLE usage_with_coding_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'task_checkpoint', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex',
            'routine_reading', 'app_act_reading', 'draft_revising', 'routine_filter', 'routine_rewrite', 'auto_review',
            'memory_upkeep', 'skill_review', 'write_up', 'coding_job'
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

INSERT INTO usage_with_coding_jobs (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
FROM usage;
DROP TABLE usage;
ALTER TABLE usage_with_coding_jobs RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);
CREATE INDEX usage_by_task ON usage (task,created_at);
