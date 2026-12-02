CREATE TABLE routines (
 id TEXT PRIMARY KEY, name TEXT NOT NULL, instruction TEXT NOT NULL,
 schedule TEXT, timezone TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 1,
 next_at REAL, max_delay_seconds INTEGER NOT NULL DEFAULT 3600, deleted INTEGER NOT NULL DEFAULT 0, created_at REAL NOT NULL,
 CHECK (schedule IS NOT NULL OR next_at IS NOT NULL OR enabled=0)
);
CREATE TABLE routine_runs (
 routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
 task_id TEXT UNIQUE REFERENCES tasks(id) ON DELETE SET NULL,
 scheduled_at REAL NOT NULL, occurrence TEXT NOT NULL, skip_reason TEXT,
 UNIQUE(routine_id,occurrence)
);
