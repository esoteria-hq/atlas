-- GitHub App accounts and explicitly selected repositories. Credentials remain in key files.
CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive', 'github')),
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
    crm_account_id TEXT,
    crm_account_name TEXT,
    crm_account_address TEXT,
    crm_user TEXT,
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at, workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name, crm_account_address, crm_user)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at, workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name, crm_account_address, crm_user FROM connections;
DROP TABLE connections;
ALTER TABLE connections_rebuilt RENAME TO connections;
CREATE TABLE github_repositories (connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE, repository_id INTEGER NOT NULL, PRIMARY KEY(connection_id,repository_id));
CREATE TABLE github_work (id TEXT PRIMARY KEY, body TEXT NOT NULL);
