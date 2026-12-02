-- What background work reported for the Coordinator to decide
-- (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md): one row a run, waiting until
-- a Coordinator run claims it, decided once that run shows or drops its card.
CREATE TABLE coordinator_reports (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('done', 'stuck', 'failed', 'answered')),
    reported_at REAL NOT NULL,
    claimed_by TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    number INTEGER,
    decision TEXT CHECK (decision IN ('show', 'drop', 'stuck')),
    reason TEXT NOT NULL DEFAULT '',
    decided_at REAL,
    -- A stuck report's blocker and its one fix (or its question), as the run reported them, and
    -- the user's answer once they gave it.
    stuck_reason TEXT,
    stuck_fix TEXT CHECK (stuck_fix IN ('connect', 'take_over', 'try_again', 'answer')),
    connector TEXT,
    question TEXT,
    answer TEXT
);
CREATE INDEX coordinator_reports_waiting ON coordinator_reports(decision, claimed_by);
