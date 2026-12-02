-- Retain connected-source lists and their native record identities without inventing Apollo IDs.
CREATE TABLE prospect_lists_connected (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    ask TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL CHECK (length(source) BETWEEN 1 AND 80),
    search TEXT NOT NULL DEFAULT '{}',
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    tool_call_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
INSERT INTO prospect_lists_connected SELECT * FROM prospect_lists;
DROP TABLE prospect_lists;
ALTER TABLE prospect_lists_connected RENAME TO prospect_lists;
ALTER TABLE prospect_rows ADD COLUMN provider_record_id TEXT NOT NULL DEFAULT '';
