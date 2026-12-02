-- The tasks whose user asked to review their edits before they are applied (atlas/store/
-- review_first.py): the root task of the work, so its Subagents keep it too.
CREATE TABLE review_first_tasks (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    asked_at REAL NOT NULL
);
