-- Atlas's own finished work goes 30 days after it ended (`store.finished_work`,
-- docs/adr/2026-11-05-atlas-own-finished-work-goes-after-30-days.md). What outlives its session:
-- the session's source by its id, so a memory line it wrote still says it came from Atlas's own
-- work, and how a Rolodex reading's or a routine run's task ended and when (a routine run's words
-- too, in a table of its own: routine_runs is written by position, so it takes no new column),
-- so What Atlas did keeps their rows.
CREATE TABLE expired_sessions (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    expired_at REAL NOT NULL
);
ALTER TABLE rolodex_readings ADD COLUMN ended TEXT;
ALTER TABLE rolodex_readings ADD COLUMN ended_at REAL;
CREATE TABLE expired_routine_runs (
    task_id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL,
    ended TEXT NOT NULL,
    ended_at REAL NOT NULL,
    words TEXT NOT NULL DEFAULT ''
);
