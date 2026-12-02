-- Pending source recovery belongs to its occurrence and survives engine restart.
CREATE TABLE routine_retries (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 attempts INTEGER NOT NULL,
 next_at REAL NOT NULL,
 reason TEXT NOT NULL
);
