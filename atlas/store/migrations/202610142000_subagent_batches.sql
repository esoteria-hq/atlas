-- A Subagent's batch is the assigning parent's execution epoch; reported marks a finished
-- Subagent whose batch the parent has been woken to tell the rep about. Subagents finished
-- before batches existed were already told about.
ALTER TABLE tasks ADD COLUMN batch INTEGER;
ALTER TABLE tasks ADD COLUMN reported INTEGER NOT NULL DEFAULT 0;
-- reporting marks a parent woken to tell the rep about a finished batch, until that run ends.
ALTER TABLE tasks ADD COLUMN reporting INTEGER NOT NULL DEFAULT 0;
UPDATE tasks SET reported=1
WHERE parent_id IS NOT NULL AND status IN ('completed','failed','stopped');
