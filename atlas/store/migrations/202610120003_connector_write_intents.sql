-- Retain connector mutation intent and receipts before crossing the provider boundary.
CREATE TABLE connector_write_intents (
    connection_id TEXT NOT NULL,
    request_id TEXT NOT NULL,
    operation TEXT NOT NULL,
    payload TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    result TEXT,
    PRIMARY KEY (connection_id, request_id)
);
