-- Server-authoritative cross-device read cursors, pins, sync preferences, and reconnect alerts.
CREATE TABLE IF NOT EXISTS session_seen_cursors (
    session_id TEXT PRIMARY KEY,
    seen_at REAL NOT NULL,
    last_message_id TEXT,
    updated_at REAL NOT NULL,
    updated_by_device TEXT
);

CREATE TABLE IF NOT EXISTS user_pins (
    kind TEXT NOT NULL CHECK (kind IN ('session', 'library')),
    item_id TEXT NOT NULL,
    pinned_at REAL NOT NULL,
    updated_by_device TEXT,
    PRIMARY KEY (kind, item_id)
);

CREATE TABLE IF NOT EXISTS sync_preferences (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS reconnect_alert_deliveries (
    routine_id TEXT NOT NULL,
    provider TEXT NOT NULL,
    channel TEXT NOT NULL CHECK (channel IN ('slack', 'teams')),
    delivered_at REAL NOT NULL,
    status TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (routine_id, provider, channel)
);
