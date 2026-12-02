CREATE TABLE campaign_events (
    id TEXT PRIMARY KEY,
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(kind IN ('sent','reply','delivered','bounce','optout')),
    email TEXT NOT NULL,
    sequence_step_id TEXT NOT NULL,
    thread_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    observed_at REAL NOT NULL,
    evidence_json TEXT NOT NULL,
    UNIQUE(campaign_id,connection_id,external_id,kind)
);
