-- A change a routine watches that arrives while the routine's next run still waits to start is
-- attached to that run instead of queuing another (`scheduler.enqueue`), so a burst for one
-- routine takes one place in the shared queue, not one per change; the run's first message lists
-- every attached change (`scheduler.first_message`). The occurrence keeps a change attached once
-- (.scratch/routines-rework/issues/01-busy-routine-cannot-block-others.md).
CREATE TABLE routine_run_changes (
 routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
 occurrence TEXT NOT NULL,
 task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
 what_changed TEXT NOT NULL,
 attached_at REAL NOT NULL,
 PRIMARY KEY (routine_id, occurrence)
);
CREATE INDEX routine_run_changes_by_task ON routine_run_changes(task_id);
