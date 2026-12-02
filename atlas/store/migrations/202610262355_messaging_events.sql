-- Verified incoming messages, outbound acceptances and delivery evidence survive engine restarts.
CREATE TABLE messaging_events (
    id INTEGER PRIMARY KEY,
    connection_id TEXT NOT NULL,
    provider TEXT NOT NULL CHECK (provider IN ('twilio', 'whatsapp_business')),
    event_key TEXT NOT NULL,
    message_id TEXT NOT NULL,
    direction TEXT NOT NULL CHECK (direction IN ('inbound', 'outbound', 'status')),
    status TEXT NOT NULL,
    from_address TEXT NOT NULL,
    to_address TEXT NOT NULL,
    account_sid TEXT NOT NULL DEFAULT '',
    provider_time REAL,
    received_at REAL NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    num_media INTEGER NOT NULL DEFAULT 0 CHECK (num_media >= 0),
    UNIQUE(connection_id, event_key)
);
CREATE INDEX messaging_events_recent ON messaging_events(connection_id, received_at DESC, id DESC);
CREATE INDEX messaging_events_message ON messaging_events(connection_id, message_id, id);
CREATE INDEX messaging_events_inbound ON messaging_events(connection_id, direction, from_address, provider_time);
