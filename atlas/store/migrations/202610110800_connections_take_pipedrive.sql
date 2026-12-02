-- Connections may be Pipedrive accounts: the table accepts 'pipedrive'. A Pipedrive connection's
-- account key is its company account's id and the rep's user id there, such as 7701:9101, and its
-- CRM account's address is the company's own API address (https://northwind.pipedrive.com). The
-- check names every provider Atlas connects, Salesforce included, as the Salesforce rebuild
-- (202610110700) does, so the two agree whichever runs last. SQLite can't change a CHECK in place,
-- so the table is rebuilt; every row is kept with its rowid, which is the order the rep made them
-- in. Migrations run with foreign keys off, so the Rolodex's rows that name a connection stay as
-- they are.

CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (
        provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive')
    ),
    -- Lowercase. In Slack and Notion, the rep's email in that workspace; in a CRM, the rep's email there.
    address TEXT NOT NULL,
    -- What tells the provider's accounts apart, so the same account signed in twice is one
    -- connection: the address for Google and Microsoft; in Slack and Notion the workspace's id and the
    -- rep's member id there, such as T0ACME:U0PRIYA; in a CRM the account's id and the rep's
    -- user there, such as 4512345:301 (in Salesforce, the org's id and the user's).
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
    -- that differs by account (empty for HubSpot; Salesforce's instance; Pipedrive's company
    -- address), and the rep's own user there (HubSpot: their owner id; Salesforce and Pipedrive:
    -- their user id).
    crm_account_id TEXT,
    crm_account_name TEXT,
    crm_account_address TEXT,
    crm_user TEXT,
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
     workspace_id, workspace_name, workspace_address,
     crm_account_id, crm_account_name, crm_account_address, crm_user)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
    workspace_id, workspace_name, workspace_address,
    crm_account_id, crm_account_name, crm_account_address, crm_user
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;
