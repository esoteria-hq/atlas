ALTER TABLE tasks ADD COLUMN queue_order INTEGER NOT NULL DEFAULT 0;
CREATE TABLE task_checkpoints (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    generation INTEGER NOT NULL,
    instruction_revision TEXT NOT NULL,
    coverage TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (task_id,generation)
);
WITH RECURSIVE fenced(id) AS (
    SELECT id FROM tasks WHERE stop_requested=1 OR superseded=1
        OR wait_reason IN ('sign-in','reconciliation','budget')
    UNION
    SELECT child.id FROM tasks child JOIN fenced parent ON child.parent_id=parent.id
)
UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,iterations=0
WHERE status='waiting' AND wait_reason='iterations' AND id NOT IN (SELECT id FROM fenced)
AND NOT EXISTS (SELECT 1 FROM task_steps WHERE task_id=tasks.id AND status IN ('started','uncertain'));
