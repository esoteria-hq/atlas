-- When a task's model call first failed in its current run of tries, so its retry budget is time
-- since then (`task_progress.defer`). A table of its own, so the release before, which writes
-- task_retries' three columns by position, still runs on a migrated database.
CREATE TABLE task_retry_starts (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    failed_at REAL NOT NULL
);
