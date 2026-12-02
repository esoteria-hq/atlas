ALTER TABLE tasks ADD COLUMN last_notice TEXT;
CREATE TABLE task_notifications (
 id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 session_id TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL, created_at REAL NOT NULL,
 delivered INTEGER NOT NULL DEFAULT 0, device_id TEXT, lease_until REAL NOT NULL DEFAULT 0
);
