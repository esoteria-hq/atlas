-- Link Atlas Code sessions to the persistent Teammate that launched them, and track every
-- delegated coding turn so its completion wakes that Teammate once.
ALTER TABLE code_sessions ADD COLUMN teammate_id TEXT REFERENCES teammates(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS idx_code_sessions_teammate
    ON code_sessions(teammate_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS teammate_code_runs (
    id TEXT PRIMARY KEY,
    code_session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    code_task_id TEXT NOT NULL UNIQUE REFERENCES tasks(id) ON DELETE CASCADE,
    teammate_id TEXT NOT NULL REFERENCES teammates(id) ON DELETE CASCADE,
    reply_to_teammate_id TEXT REFERENCES teammates(id) ON DELETE SET NULL,
    reply_to_teammate_name TEXT,
    title TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    delivered_at REAL,
    waiting_notified_key TEXT
);

CREATE INDEX IF NOT EXISTS idx_teammate_code_runs_pending
    ON teammate_code_runs(delivered_at, created_at ASC);

CREATE INDEX IF NOT EXISTS idx_teammate_code_runs_teammate
    ON teammate_code_runs(teammate_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_teammate_code_runs_session
    ON teammate_code_runs(code_session_id, created_at DESC);
