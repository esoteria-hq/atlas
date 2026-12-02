-- Main model calls since the rep's latest direction to the Task (or, for a Subagent, its
-- assignment or the parent's latest direction): past `check_in_calls` the Task checks in, past
-- `subagent_calls` a Subagent reports back.
ALTER TABLE tasks ADD COLUMN calls_since_direction INTEGER NOT NULL DEFAULT 0;
