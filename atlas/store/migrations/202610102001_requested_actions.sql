CREATE TABLE requested_actions (
    action_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    UNIQUE(task_id,action_id)
);
