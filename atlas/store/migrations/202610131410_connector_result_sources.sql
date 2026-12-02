-- Exact connector evidence belongs to its task and is deleted with that task.
CREATE TABLE connector_result_sources (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    answer TEXT NOT NULL,
    PRIMARY KEY (task_id, call_id)
);
