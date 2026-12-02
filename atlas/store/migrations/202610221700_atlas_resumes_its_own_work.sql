-- Atlas picking its own work up again after it lost its place (a checkpoint it couldn't save):
-- how many times it has, and when it next may (`store.resumes`). 2026-10-22: a first look's
-- failed save sat as a stuck card asking the user to Try again.
CREATE TABLE task_resumes (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    attempts INTEGER NOT NULL,
    next_at REAL NOT NULL
);
