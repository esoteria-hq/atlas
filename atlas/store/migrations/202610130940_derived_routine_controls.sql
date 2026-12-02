-- Historical origins remain readable after the rep deliberately changes a goal.
ALTER TABLE routine_origins ADD COLUMN active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0,1));
ALTER TABLE execution_cards ADD COLUMN delivery_paused INTEGER NOT NULL DEFAULT 0 CHECK (delivery_paused IN (0,1));
ALTER TABLE tasks ADD COLUMN paused_by_routine TEXT;
CREATE TABLE routine_controls (
    routine_id TEXT PRIMARY KEY REFERENCES routines(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK (state IN ('paused','stopped'))
);
CREATE TABLE routine_schedule_dispatches (
    dispatch_key TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE
);
INSERT INTO routine_schedule_dispatches SELECT dispatch_key,routine_id FROM routine_origins;
