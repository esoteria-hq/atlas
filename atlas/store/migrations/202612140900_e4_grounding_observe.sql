ALTER TABLE coordinator_reports ADD COLUMN report_state TEXT;
ALTER TABLE coordinator_reports ADD COLUMN human_action TEXT;
ALTER TABLE coordinator_reports ADD COLUMN evidence_summary TEXT;

ALTER TABLE routines ADD COLUMN mode TEXT NOT NULL DEFAULT 'active';

CREATE TABLE routine_observe_log (
    id TEXT PRIMARY KEY,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    occurrence TEXT NOT NULL,
    source TEXT NOT NULL,
    resource TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    evidence_quote TEXT NOT NULL DEFAULT '',
    observed_at REAL NOT NULL
);

CREATE INDEX routine_observe_log_routine ON routine_observe_log(routine_id, observed_at DESC);
CREATE UNIQUE INDEX routine_observe_log_occurrence ON routine_observe_log(routine_id, occurrence);
