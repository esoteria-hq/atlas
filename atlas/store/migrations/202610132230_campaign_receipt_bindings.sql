CREATE TABLE campaign_operation_cards (
    card_id TEXT PRIMARY KEY,
    operation_id TEXT NOT NULL REFERENCES campaign_operations(id) ON DELETE CASCADE
);
CREATE INDEX campaign_operations_call ON campaign_operations(task_id,call_id);
