-- Connections may be with any of the 29 CRMs and prospecting apps of the apps table
-- (.scratch/more-apps/spec.md), all admitted at once so each app that joins the table later needs
-- no rebuild of its own: Attio, Close, folk, Streak, Day.ai, Affinity, ActiveCampaign, Copper,
-- Nutshell, Hunter, Prospeo, RocketReach, Anymail Finder, Findymail, Lusha, LeadMagic, Dropcontact,
-- Bouncer, SignalHire, Tomba, Icypeas, FullEnrich, ZeroBounce, TheirStack, Store Leads, Explorium,
-- Coresignal, Smartlead and n8n. An app that says who is signed in keys its connections by the
-- fields that make its account (Hunter's team and email, such as 1001:priya@acme.com); one that
-- doesn't keeps one connection, keyed by the empty string. SQLite can't change a CHECK in place, so
-- the table is rebuilt naming every provider every earlier rebuild named, Linear, Figma and the
-- public research sources (ScrapeCreators, YouTube, X, Xquik, Reddit) of the rebuilds before this
-- one among them; it runs after the last of those (202610120018), so it decides the list. Every
-- column and row is kept with its rowid, which is the order the rep made them in
-- (docs/adr/2026-10-11-provider-rebuilds-preserve-every-provider.md). Migrations run with foreign
-- keys off, so the rows that name a connection stay as they are.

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
                     'explorium', 'coresignal', 'smartlead', 'n8n')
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
    -- names, or empty.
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
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
     workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
     crm_account_address, crm_user, settings, notice)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
    workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
    crm_account_address, crm_user, settings, notice
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;
