-- The Rolodex's readings (atlas/store/rolodex_readings.py): each run Atlas started to read the
-- user's sources into the Rolodex's pages, by kind and the user's day it began on, so a night
-- reads once and each kind's spending is summed. And a run's own spending cap, which only the
-- Rolodex's readings set (.scratch/rolodex-wiki/spec.md, Guardrails code keeps, 6).
ALTER TABLE tasks ADD COLUMN spend_cap_usd REAL CHECK (spend_cap_usd IS NULL OR spend_cap_usd >= 0);
CREATE TABLE rolodex_readings (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('first_fill', 'nightly', 'documents', 'upload')),
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    day TEXT NOT NULL,
    started_at REAL NOT NULL,
    -- Whether a Mac with Files on was on the line when it began, so its documents could be read.
    mac_on_line INTEGER NOT NULL DEFAULT 0,
    -- Whether log.md says how it ended, for one that stopped short.
    noted INTEGER NOT NULL DEFAULT 0,
    -- The files handed in it was given to read (an upload reading's), as JSON ids.
    uploads TEXT NOT NULL DEFAULT '[]'
);
CREATE INDEX rolodex_readings_by_kind ON rolodex_readings (kind, day);
