CREATE TABLE campaign_logging_retries (
    failed_operation_id TEXT PRIMARY KEY REFERENCES campaign_operations(id),
    retry_operation_id TEXT NOT NULL UNIQUE REFERENCES campaign_operations(id),
    created_at REAL NOT NULL
);
