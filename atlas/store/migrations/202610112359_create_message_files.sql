-- The files the rep sends with a chat message (atlas.store.message_files): uploaded in chunks
-- before the message goes, then named by the stored rep message they came with.
CREATE TABLE message_files (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    message_id INTEGER REFERENCES messages(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    size INTEGER NOT NULL,
    received INTEGER NOT NULL DEFAULT 0,
    digest TEXT,
    created_at REAL NOT NULL
);
CREATE INDEX message_files_by_session ON message_files(session_id);
CREATE INDEX message_files_by_message ON message_files(message_id);
