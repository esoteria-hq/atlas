CREATE TABLE task_progress (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    operation TEXT NOT NULL
);
CREATE INDEX task_progress_by_task ON task_progress(task_id,id);
CREATE TABLE task_retries (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL,
    next_at REAL NOT NULL
);
