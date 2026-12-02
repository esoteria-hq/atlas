ALTER TABLE messages ADD COLUMN task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE;
CREATE INDEX messages_task ON messages(task_id);
CREATE TABLE task_cleanup (
 task_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, trigger TEXT NOT NULL,
 epoch INTEGER NOT NULL, attempts INTEGER NOT NULL DEFAULT 0, retry_at REAL NOT NULL DEFAULT 0
);
