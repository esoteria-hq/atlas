-- Connections may be the rep's campaign apps: Apollo (signed in; its account key is the Apollo
-- team and user, such as t-acme:u-priya), and Instantly and Clay (a key the rep pastes). Each
-- connection also keeps a small settings record, the answers the rep gave when connecting it (a
-- JSON object of strings by setting id, such as whether something already records their Instantly
-- emails in their CRM; empty for most), and what the rep should know of it while it works from its
-- last connect (`notice`, such as a Clay research function Atlas couldn't find; NULL when
-- nothing). SQLite can't change a CHECK in place, so the table is rebuilt; every column and row is
-- kept with its rowid, which is the order the rep made them in. Migrations run with foreign keys
-- off, so the rows that name a connection stay as they are.

CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (
        provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive',
                     'github', 'apollo', 'instantly', 'clay')
    ),
    -- Lowercase. In Slack and Notion, the rep's email in that workspace; in a CRM, the rep's email
    -- there; empty for Instantly, whose key belongs to a workspace.
    address TEXT NOT NULL,
    -- What tells the provider's accounts apart, so the same account signed in twice is one
    -- connection: the address for Google and Microsoft; in Slack and Notion the workspace's id and
    -- the rep's member id there, such as T0ACME:U0PRIYA; in a CRM the account's id and the rep's
    -- user there, such as 4512345:301; in Apollo the team's id and the user's; in Instantly the
    -- workspace; in Clay the workspace and user.
    account_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    -- The scopes the account granted, space-separated.
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    -- Why it needs reconnecting, in the rep's words; NULL while connected.
    problem TEXT,
    connected_at REAL NOT NULL,
    -- Slack and Notion only: workspace id/name; its address is empty for Notion, NULL otherwise.
    workspace_id TEXT,
    workspace_name TEXT,
    workspace_address TEXT,
    -- A CRM only, NULL otherwise: the CRM account's id, its name, where its API is reached when
    -- that differs by account, and the rep's own user there.
    crm_account_id TEXT,
    crm_account_name TEXT,
    crm_account_address TEXT,
    crm_user TEXT,
    settings TEXT NOT NULL DEFAULT '{}',
    notice TEXT,
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
     workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
     crm_account_address, crm_user)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
    workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
    crm_account_address, crm_user
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;
