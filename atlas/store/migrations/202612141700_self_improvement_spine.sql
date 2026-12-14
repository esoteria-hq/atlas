-- Unified self-improvement signal, attribution, refinement ledger, and closed-loop outcome tables.

CREATE TABLE IF NOT EXISTS draft_revisions (
    id TEXT PRIMARY KEY,
    card_id TEXT NOT NULL,
    card_kind TEXT NOT NULL,
    words TEXT NOT NULL,
    before_payload TEXT NOT NULL,
    after_payload TEXT NOT NULL,
    created_at REAL NOT NULL,
    consumed_at REAL
);
CREATE INDEX IF NOT EXISTS idx_draft_revisions_created ON draft_revisions(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_draft_revisions_card ON draft_revisions(card_id);

CREATE TABLE IF NOT EXISTS attribution_events (
    id TEXT PRIMARY KEY,
    run_id TEXT,
    session_id TEXT,
    card_id TEXT,
    card_kind TEXT,
    surface TEXT NOT NULL,
    routine_id TEXT,
    skills_json TEXT NOT NULL DEFAULT '[]',
    subagents_json TEXT NOT NULL DEFAULT '[]',
    harness_entries_json TEXT NOT NULL DEFAULT '[]',
    outcome TEXT NOT NULL,
    edit_ratio REAL,
    edit_summary TEXT,
    non_pick_reason TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attribution_events_created ON attribution_events(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_attribution_events_card ON attribution_events(card_id);

CREATE TABLE IF NOT EXISTS refinement_ledger (
    id TEXT PRIMARY KEY,
    trigger TEXT NOT NULL,
    summary TEXT NOT NULL,
    rationale TEXT NOT NULL,
    expected_outcome TEXT NOT NULL,
    baseline_metric REAL,
    status TEXT NOT NULL,
    scope TEXT NOT NULL,
    edits_json TEXT NOT NULL,
    rollback_of TEXT,
    created_at REAL NOT NULL,
    evaluated_at REAL
);
CREATE INDEX IF NOT EXISTS idx_refinement_ledger_created ON refinement_ledger(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_refinement_ledger_status ON refinement_ledger(status);

CREATE TABLE IF NOT EXISTS harness_entry_outcomes (
    id TEXT PRIMARY KEY,
    entry_key TEXT NOT NULL,
    run_id TEXT,
    card_id TEXT,
    edit_ratio REAL,
    acted_on INTEGER NOT NULL DEFAULT 0,
    failed INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_harness_entry_outcomes_key ON harness_entry_outcomes(entry_key, created_at DESC);
