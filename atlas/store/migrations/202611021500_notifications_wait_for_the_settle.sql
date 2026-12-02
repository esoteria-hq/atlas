-- Simultaneous unasked cards are compared before their notices ring; the task binding survives
-- a restart, and failed comparisons retry once before letting the notices through.
ALTER TABLE task_notifications ADD COLUMN settlement_checked INTEGER NOT NULL DEFAULT 0;
ALTER TABLE task_notifications ADD COLUMN settlement_task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL;
ALTER TABLE task_notifications ADD COLUMN settlement_attempts INTEGER NOT NULL DEFAULT 0;
UPDATE task_notifications SET settlement_checked=1 WHERE device_id IS NOT NULL;
