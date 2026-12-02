-- Preserve connection identities and order while allowing Notion authorizations.

CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'slack', 'notion')),
    -- Lowercase. In Slack and Notion, the rep's email in that workspace.
    address TEXT NOT NULL,
    -- What tells the provider's accounts apart, so the same account signed in twice is one
    -- connection: the address for Google and Microsoft; in Slack and Notion the workspace's id and the
    -- rep's member id there, such as T0ACME:U0PRIYA.
    account_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    -- The scopes the account granted, space-separated.
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    -- Why it needs reconnecting, in the rep's words; NULL while connected.
    problem TEXT,
    connected_at REAL NOT NULL,
    -- Slack and Notion only, NULL otherwise: workspace id and name; address empty for Notion.
    workspace_id TEXT,
    workspace_name TEXT,
    workspace_address TEXT,
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at, workspace_id, workspace_name, workspace_address)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at, workspace_id, workspace_name, workspace_address FROM connections;

DROP TABLE connections;
ALTER TABLE connections_rebuilt RENAME TO connections;
