CREATE TABLE task_checkpoint_attempts (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL,
    revision TEXT NOT NULL,
    attempts INTEGER NOT NULL,
    PRIMARY KEY (task_id,generation,revision)
);
