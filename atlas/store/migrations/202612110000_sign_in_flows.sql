-- Pending OAuth sign-in flows kept across engine restarts by the SHA-256 of their state token.
-- Each flow is consumed once on callback return and expires after one hour.

CREATE TABLE sign_in_flows (
    state_sha256 TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    verifier TEXT NOT NULL,
    redirect_uri TEXT NOT NULL,
    started_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    at TEXT,
    settings_json TEXT NOT NULL DEFAULT '{}',
    admin_link TEXT
);

CREATE INDEX idx_sign_in_flows_expires_at ON sign_in_flows (expires_at);
