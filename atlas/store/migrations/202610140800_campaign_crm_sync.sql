CREATE TABLE campaign_crm_contacts (
    crm_account_key TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    email TEXT NOT NULL,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    PRIMARY KEY(crm_account_key,email)
);
CREATE TABLE campaign_crm_events (
    event_id TEXT NOT NULL REFERENCES campaign_events(id),
    crm_account_key TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    email TEXT NOT NULL,
    operation_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('completed','failed','waiting','uncertain','started')),
    problem TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL,
    PRIMARY KEY(event_id,crm_account_key,email)
);
