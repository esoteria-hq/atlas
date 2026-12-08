CREATE TABLE mac_shell_jobs (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    device_id TEXT NOT NULL,
    stopped INTEGER NOT NULL DEFAULT 0 CHECK (stopped IN (0, 1)),
    stop_sent INTEGER NOT NULL DEFAULT 0 CHECK (stop_sent IN (0, 1)),
    started_at REAL NOT NULL
);
CREATE INDEX mac_shell_jobs_task ON mac_shell_jobs(task_id);
CREATE INDEX mac_shell_jobs_session ON mac_shell_jobs(session_id);
