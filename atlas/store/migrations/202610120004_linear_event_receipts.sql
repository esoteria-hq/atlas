-- Durable verified receipts, bound to the routine revision accepted at delivery.
CREATE TABLE linear_event_receipts (
    id TEXT PRIMARY KEY,
    route TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    routine_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    delivery_id TEXT NOT NULL,
    payload_hash TEXT NOT NULL,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    handled INTEGER NOT NULL DEFAULT 0,
    problem TEXT,
    retry_at REAL NOT NULL DEFAULT 0,
    UNIQUE (route, delivery_id),
    UNIQUE (route, payload_hash)
);
