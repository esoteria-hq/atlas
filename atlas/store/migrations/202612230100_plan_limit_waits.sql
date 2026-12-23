-- The limit a task waits out (`tasks.wait_reason` 'plan-limit'): whose it is, what it said and when
-- it resets, for the user to read and choose by, and whether they chose to wait it out. Its next
-- try, when it has one, is `task_retries`'.
CREATE TABLE plan_limit_waits (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    plan TEXT NOT NULL,
    said TEXT NOT NULL,
    resets_at REAL,
    met_at REAL NOT NULL,
    user_waits INTEGER NOT NULL DEFAULT 0
) WITHOUT ROWID;
