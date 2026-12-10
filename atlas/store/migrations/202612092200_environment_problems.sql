-- Structured, secret-free environment or tool failures reported by unattended runs
-- (atlas/store/environment_problems.py). Kept 90 days and cleared by Forget everything.
CREATE TABLE IF NOT EXISTS environment_problems (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT,
    task_id TEXT,
    toolset TEXT NOT NULL,
    category TEXT NOT NULL,
    tool_name TEXT NOT NULL,
    summary TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    first_reported_at REAL NOT NULL,
    last_reported_at REAL NOT NULL,
    occurrences INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS environment_problems_by_fingerprint
    ON environment_problems (fingerprint, last_reported_at DESC);

CREATE INDEX IF NOT EXISTS environment_problems_by_reported
    ON environment_problems (first_reported_at DESC);
