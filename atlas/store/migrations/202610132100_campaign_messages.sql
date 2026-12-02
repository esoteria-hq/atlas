CREATE TABLE campaign_messages (
    campaign_id TEXT NOT NULL REFERENCES campaigns(id) ON DELETE CASCADE,
    email TEXT NOT NULL,
    sequence_step_id TEXT NOT NULL,
    person_id TEXT NOT NULL,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id),
    connection_id TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY(campaign_id,email,sequence_step_id)
);
