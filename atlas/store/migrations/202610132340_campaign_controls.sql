CREATE TABLE campaign_controls (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id),
    revision INTEGER NOT NULL,
    connection_id TEXT NOT NULL,
    external_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('started','completed','failed','uncertain')),
    result_json TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,revision)
);
CREATE TABLE campaign_bounced_addresses (
    email TEXT PRIMARY KEY,
    event_id TEXT NOT NULL REFERENCES campaign_events(id),
    observed_at REAL NOT NULL
);
