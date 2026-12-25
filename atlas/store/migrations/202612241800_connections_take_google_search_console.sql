-- Add google_search_console as a first-class provider while retaining every existing
-- connection column and row.
CREATE TABLE connections_rebuilt (
    id TEXT PRIMARY KEY,
    provider TEXT NOT NULL CHECK (
        provider IN ('google', 'microsoft', 'slack', 'notion', 'hubspot', 'salesforce', 'pipedrive',
                     'github', 'apollo', 'instantly', 'clay', 'linear', 'figma', 'scrapecreators',
                     'youtube', 'x_official', 'xquik', 'reddit',
                     'attio', 'close', 'folk', 'streak', 'dayai', 'affinity', 'activecampaign',
                     'copper', 'nutshell', 'hunter', 'prospeo', 'rocketreach', 'anymailfinder',
                     'findymail', 'lusha', 'leadmagic', 'dropcontact', 'bouncer', 'signalhire',
                     'tomba', 'icypeas', 'blitz', 'fullenrich', 'zerobounce', 'theirstack', 'storeleads',
                     'explorium', 'coresignal', 'monid', 'treg', 'smartlead', 'n8n',
                     'stripe', 'link', 'ramp', 'brex', 'mercury', 'expensify', 'navan',
                     'quickbooks', 'xero',
                     'atlassian', 'asana', 'monday', 'clickup', 'todoist', 'airtable',
                     'calendly', 'fireflies', 'intercom', 'dropbox', 'gamma', 'canva', 'miro', 'custom_mcp', 'firecrawl', 'mailgun', 'zoho_crm', 'zoho_desk', 'exa', 'apify', 'bright_data', 'agentmail', 'twilio', 'whatsapp_business', 'dataverse', 'glean', 'zoho_books',
                     'okta', 'gusto', 'docusign', 'x', 'linkedin_publish',
                     'datadog', 'pagerduty', 'aws',
                     'bigquery', 'snowflake', 'shopify', 'google_analytics', 'google_search_console',
                     'google_ads', 'meta_ads',
                     'square', 'instagram', 'plaid', 'mixpanel', 'box', 'zoom', 'workday')
    ),
    address TEXT NOT NULL,
    account_key TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    scopes TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'connected' CHECK (state IN ('connected', 'needs_reconnect')),
    problem TEXT,
    connected_at REAL NOT NULL,
    workspace_id TEXT,
    workspace_name TEXT,
    workspace_address TEXT,
    crm_account_id TEXT,
    crm_account_name TEXT,
    crm_account_address TEXT,
    crm_user TEXT,
    settings TEXT NOT NULL DEFAULT '{}',
    notice TEXT,
    connected_by TEXT,
    atlas_supplied INTEGER NOT NULL DEFAULT 0 CHECK (atlas_supplied IN (0, 1)),
    sign_out_reason TEXT,
    signed_out_at REAL,
    last_revoked_at REAL,
    repeat_explained_at REAL,
    blocked_scopes TEXT NOT NULL DEFAULT '',
    UNIQUE (provider, account_key)
);

INSERT INTO connections_rebuilt
    (rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
     workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
     crm_account_address, crm_user, settings, notice, connected_by, atlas_supplied,
     sign_out_reason, signed_out_at, last_revoked_at, repeat_explained_at, blocked_scopes)
SELECT rowid, id, provider, address, account_key, name, scopes, state, problem, connected_at,
    workspace_id, workspace_name, workspace_address, crm_account_id, crm_account_name,
    crm_account_address, crm_user, settings, notice, connected_by, atlas_supplied,
    sign_out_reason, signed_out_at, last_revoked_at, repeat_explained_at, blocked_scopes
FROM connections;

DROP TABLE connections;

ALTER TABLE connections_rebuilt RENAME TO connections;
