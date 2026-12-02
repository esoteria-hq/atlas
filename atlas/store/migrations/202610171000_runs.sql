-- One row per run (GLOSSARY: Run), begun as the harness starts it and ended on every way it can
-- end. Its Trace hangs from it; deleting the session deletes its runs.
CREATE TABLE runs (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT,
    trigger TEXT NOT NULL,
    toolset TEXT NOT NULL,
    surface TEXT,
    prompt_version TEXT,
    model TEXT NOT NULL,
    started_at REAL NOT NULL,
    ended_at REAL,
    ending TEXT CHECK (ending IN (
        'answered', 'waiting', 'stopped', 'yielded', 'failed', 'superseded', 'cancelled', 'crashed'
    )),
    -- Why it waits (the task's wait reason) or what failed, in the words the task recorded.
    detail TEXT,
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cached_tokens INTEGER NOT NULL DEFAULT 0,
    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
    cost_usd REAL NOT NULL DEFAULT 0
);
CREATE INDEX runs_by_start ON runs(started_at);
CREATE INDEX runs_by_session ON runs(session_id, started_at);
CREATE INDEX runs_by_task ON runs(task_id);
