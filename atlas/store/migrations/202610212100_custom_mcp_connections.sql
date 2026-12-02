-- User-added hosted MCP connections keep fixed provider identity and independent slots.
CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (
        provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive',
                     'github', 'apollo', 'instantly', 'clay', 'linear', 'figma', 'scrapecreators',
                     'youtube', 'x_official', 'xquik', 'reddit',
                     'attio', 'close', 'folk', 'streak', 'dayai', 'affinity', 'activecampaign',
                     'copper', 'nutshell', 'hunter', 'prospeo', 'rocketreach', 'anymailfinder',
                     'findymail', 'lusha', 'leadmagic', 'dropcontact', 'bouncer', 'signalhire',
                     'tomba', 'icypeas', 'fullenrich', 'zerobounce', 'theirstack', 'storeleads',
                     'explorium', 'coresignal', 'smartlead', 'n8n',
                     'stripe', 'link', 'ramp', 'brex', 'mercury', 'expensify', 'navan',
                     'quickbooks', 'xero',
                     'atlassian', 'asana', 'monday', 'clickup', 'todoist', 'airtable',
                     'calendly', 'fireflies', 'intercom', 'dropbox', 'gamma', 'canva', 'miro', 'custom_mcp')
    ),
    -- Lowercase. In Slack and Notion, the rep's email in that workspace; in a CRM, the rep's email
    -- there; empty for Instantly, whose key belongs to a workspace, and for an app that doesn't
    -- say who is signed in.
    address TEXT NOT NULL,
    -- What tells the provider's accounts apart, so the same account signed in twice is one
    -- connection: the address for Google and Microsoft; in Slack and Notion the workspace's id and
    -- the rep's member id there, such as T0ACME:U0PRIYA; in a CRM the account's id and the rep's
    -- user there, such as 4512345:301; in Apollo the team's id and the user's; in Instantly the
    -- workspace; in Clay the workspace and user; in an app of the apps table the fields its entry
    -- names, or empty; in a finance app the rep's user there.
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
    -- The answers the rep gave when connecting it, a JSON object of strings by setting id.
    settings TEXT NOT NULL DEFAULT '{}',
    -- What the rep should know of it while it works, from its last connect; NULL when nothing.
    notice TEXT,
    -- Who signed in to make it through an admin link (202610121400); NULL otherwise.
    connected_by TEXT,
    atlas_supplied INTEGER NOT NULL DEFAULT 0 CHECK (atlas_supplied IN (0, 1)),
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
     workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
     crm_account_address, crm_user, settings, notice, connected_by, atlas_supplied)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
    workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
    crm_account_address, crm_user, settings, notice, connected_by, atlas_supplied
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;

CREATE TABLE custom_mcp (
 connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
 url TEXT NOT NULL,
 auth TEXT NOT NULL CHECK (auth IN ('anonymous','bearer','oauth')),
 registration TEXT NOT NULL DEFAULT '',
 generation INTEGER NOT NULL DEFAULT 1,
 revision INTEGER NOT NULL DEFAULT 1,
 tools TEXT NOT NULL DEFAULT '[]',
 checked_at REAL NOT NULL
);
