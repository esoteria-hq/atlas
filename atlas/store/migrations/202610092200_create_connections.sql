-- Connections: the rep's Google and Microsoft accounts Atlas is linked to. Their tokens are not
-- here: each connection's live in its own 0600 file in the profile's credentials folder.
-- Times are Unix seconds (REAL).

CREATE TABLE connections (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft')),
    -- Lowercase, so the same account signed in twice is one connection.
    address TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    -- The scopes the account granted, space-separated.
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    -- Why it needs reconnecting, in the rep's words; NULL while connected.
    problem TEXT,
    connected_at REAL NOT NULL,
    UNIQUE (provider, address)
);
