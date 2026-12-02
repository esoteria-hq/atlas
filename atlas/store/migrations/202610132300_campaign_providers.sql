CREATE TABLE campaign_providers (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    external_id TEXT NOT NULL,
    preparation_operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    launch_operation_id TEXT REFERENCES campaign_operations(id),
    prepared_revision INTEGER NOT NULL,
    leads_json TEXT NOT NULL,
    sequence_json TEXT NOT NULL,
    snapshot_json TEXT,
    checked_at REAL,
    PRIMARY KEY(campaign_id,connection_id,external_id)
);
