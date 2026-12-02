-- Connections may be Slack workspaces. The table accepts 'slack', carries the workspace a Slack
-- connection is in, and is unique by provider and account key, since one address can be in two
-- workspaces. SQLite can't change a CHECK in place, so the table is rebuilt; every row is kept
-- with its rowid, which is the order the rep made them in.

CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'slack')),
    -- Lowercase. In Slack, the rep's email in that workspace.
    address TEXT NOT NULL,
    -- What tells the provider's accounts apart, so the same account signed in twice is one
    -- connection: the address for Google and Microsoft; in Slack the workspace's id and the
    -- rep's member id there, such as T0ACME:U0PRIYA.
    account_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    -- The scopes the account granted, space-separated.
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    -- Why it needs reconnecting, in the rep's words; NULL while connected.
    problem TEXT,
    connected_at REAL NOT NULL,
    -- Slack only, NULL otherwise: the workspace's id, name and Slack address (acme.slack.com).
    workspace_id TEXT,
    workspace_name TEXT,
    workspace_address TEXT,
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at)
SELECT rowid, id, provider, address, address, name, scopes, state, problem, connected_at
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;
