-- The memory upkeep (atlas/store/memory_upkeep.py, atlas/harness/memory_upkeep.py): when it last
-- looked for something new, and how far it has read each session the user's own words started,
-- so a restart neither loses nor repeats a learning (.scratch/atlas-memory/spec.md, Memory upkeep).
CREATE TABLE memory_upkeep_checks (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    checked_at REAL NOT NULL
);

CREATE TABLE memory_upkeep_read (
    session_id TEXT PRIMARY KEY REFERENCES sessions (id) ON DELETE CASCADE,
    -- The last message of the session the upkeep has learned from.
    read_to INTEGER NOT NULL,
    read_at REAL NOT NULL
);

-- Its model calls are recorded as `memory_upkeep`; `memory_review` stays for the rows the removed
-- memory review left, and for a release before this one.
CREATE TABLE usage_with_memory_upkeep (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT,
    task TEXT NOT NULL
        CHECK (task IN (
            'run', 'task_checkpoint', 'title', 'compression_summary', 'memory_review', 'your_voice', 'vision', 'request_scope', 'llm_wiki', 'rolodex',
            'routine_reading', 'app_act_reading', 'draft_revising', 'routine_filter', 'routine_rewrite', 'auto_review',
            'memory_upkeep'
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

INSERT INTO usage_with_memory_upkeep (
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
)
SELECT
    id, session_id, task, model, input_tokens, cached_tokens, cache_write_tokens,
    output_tokens, reasoning_tokens, cost_usd, created_at, message_id, call_id
FROM usage;
DROP TABLE usage;
ALTER TABLE usage_with_memory_upkeep RENAME TO usage;
CREATE INDEX usage_by_session ON usage (session_id, id);
CREATE INDEX usage_by_task ON usage (task,created_at);
