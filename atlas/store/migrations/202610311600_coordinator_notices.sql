-- The changes in connected apps no routine owns, waiting for the Coordinator to decide whether
-- Atlas looks into them (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md): one
-- row an observation, claimed by one Coordinator run, decided once.
CREATE TABLE coordinator_notices (
    observation_id TEXT PRIMARY KEY,
    noticed_at REAL NOT NULL,
    claimed_by TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    number INTEGER,
    decision TEXT CHECK (decision IN ('look_into', 'let_go')),
    reason TEXT NOT NULL DEFAULT '',
    decided_at REAL,
    started INTEGER NOT NULL DEFAULT 0 CHECK (started IN (0, 1))
);
