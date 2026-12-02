ALTER TABLE tasks ADD COLUMN superseded INTEGER NOT NULL DEFAULT 0;
CREATE TABLE task_authority (
    id INTEGER PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    instruction TEXT NOT NULL,
    created_at REAL NOT NULL
);
CREATE INDEX task_authority_task ON task_authority(task_id,id);
