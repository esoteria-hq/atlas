-- A routine the user set up that is stuck: only they can fix what blocks it, and the Coordinator
-- couldn't (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md). No run starts while
-- it is; the fix clears it.
CREATE TABLE routine_stuck (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    reason TEXT NOT NULL,
    fix TEXT NOT NULL CHECK (fix IN ('connect', 'take_over', 'try_again', 'answer')),
    connector TEXT,
    question TEXT,
    stuck_at REAL NOT NULL
);
-- A routine whose fix the user made, to run once at once.
CREATE TABLE routine_fixed (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    fixed_at REAL NOT NULL
);
