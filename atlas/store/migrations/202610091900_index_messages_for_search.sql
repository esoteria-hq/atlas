-- A full-text index (FTS5) over message content, kept in step with messages by triggers, for the
-- rep's session.search and the agent's session_search. Hermes's external-content pattern
-- (hermes_state_common.py FTS_SQL, commit 517b5e1; see THIRD_PARTY_NOTICES.md).

-- What the index reads: tool output only up to its first 8,192 characters. The view and the
-- triggers compute the same projection, so FTS5's 'rebuild' and 'delete' agree with what was
-- indexed.
CREATE VIEW messages_fts_src AS
    SELECT id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END AS content,
           tool_name,
           tool_calls
    FROM messages;

CREATE VIRTUAL TABLE messages_fts USING fts5(
    content,
    tool_name,
    tool_calls,
    content = 'messages_fts_src',
    content_rowid = 'id'
);

CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls
    );
END;

-- Also fires for the messages a deleted session takes with it (ON DELETE CASCADE).
CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls
    );
END;

-- Only writes to indexed columns reindex: flipping active or compacted leaves the index alone.
CREATE TRIGGER messages_fts_update AFTER UPDATE OF content, tool_name, tool_calls, role ON messages
WHEN old.content IS NOT new.content
    OR old.tool_name IS NOT new.tool_name
    OR old.tool_calls IS NOT new.tool_calls
    OR old.role IS NOT new.role
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls
    );
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls
    );
END;

-- Index the messages stored before this migration.
INSERT INTO messages_fts (messages_fts) VALUES ('rebuild');
