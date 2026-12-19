-- Durable read-to cursor for the proactive Glances bridge.
CREATE TABLE IF NOT EXISTS glance_bridge_cursor (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    read_to INTEGER NOT NULL,
    updated_at REAL NOT NULL
);
