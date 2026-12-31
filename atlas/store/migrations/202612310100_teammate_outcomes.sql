CREATE TABLE teammate_outcomes (
    id TEXT PRIMARY KEY,
    teammate_id TEXT NOT NULL REFERENCES teammates(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    title TEXT NOT NULL,
    goal TEXT NOT NULL DEFAULT '',
    metric_name TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT '',
    cadence TEXT NOT NULL DEFAULT 'daily' CHECK(cadence IN ('hourly', 'daily', 'weekly')),
    direction TEXT NOT NULL DEFAULT 'up' CHECK(direction IN ('up', 'down')),
    baseline REAL,
    target REAL,
    info TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK(status IN (
        'proposed', 'scoping', 'awaiting_approval', 'running', 'paused_budget', 'completed', 'stopped'
    )),
    revision INTEGER NOT NULL DEFAULT 1,
    budget_period TEXT NOT NULL DEFAULT 'none' CHECK(budget_period IN ('none', 'lifetime', 'monthly')),
    budget_usd REAL,
    tasks_json TEXT NOT NULL DEFAULT '[]',
    pending_approval_json TEXT,
    report_routine_id TEXT,
    started_at REAL,
    completed_at REAL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_teammate_outcomes_active
    ON teammate_outcomes (teammate_id, deleted, status);

CREATE TABLE teammate_outcome_readings (
    id TEXT PRIMARY KEY,
    outcome_id TEXT NOT NULL REFERENCES teammate_outcomes(id) ON DELETE CASCADE,
    observed_at REAL NOT NULL,
    value REAL NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX idx_teammate_outcome_readings_outcome
    ON teammate_outcome_readings (outcome_id, deleted, observed_at);

CREATE TABLE teammate_outcome_cards (
    id TEXT PRIMARY KEY,
    outcome_id TEXT NOT NULL REFERENCES teammate_outcomes(id) ON DELETE CASCADE,
    teammate_id TEXT NOT NULL REFERENCES teammates(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('metric', 'plan', 'change', 'budget', 'complete', 'stop')),
    revision INTEGER NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending' CHECK(state IN ('pending', 'approved', 'declined', 'superseded')),
    snapshot_json TEXT NOT NULL,
    created_at REAL NOT NULL,
    resolved_at REAL
);

CREATE INDEX idx_teammate_outcome_cards_session
    ON teammate_outcome_cards (teammate_id, session_id, created_at);
