-- Snapshot accounts before the immutable Notion rebuild.
-- Decision: docs/adr/2026-10-11-provider-rebuilds-preserve-every-provider.md.

CREATE TABLE connections_before_notion AS
SELECT rowid AS original_rowid, * FROM connections;

-- Keys longer than every existing key cannot collide, even with an explicitly chosen key.
-- Until the restore, CRM rows are inactive placeholders with their referring ids intact.
UPDATE connections
SET provider = 'google',
    account_key = hex(zeroblob(
        (SELECT coalesce(max(length(account_key)), 0) + 1 FROM connections_before_notion)
    )) || ':' || id,
    state = 'needs_reconnect',
    problem = 'Atlas is upgrading these accounts.'
WHERE provider IN ('hubspot', 'salesforce', 'pipedrive')
    AND NOT EXISTS (
        SELECT 1 FROM applied_migrations
        WHERE name = '202610111130_connections_allow_notion.sql'
    );
