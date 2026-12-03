-- messages_fts reads each message together with its chat's title, so the model's SearchPastChats
-- finds "yes, send it at 40% off" by its chat's "Acme renewal pricing" (ESO-515). The index stays
-- external-content over messages_fts_src, whose title is the session's title now. FTS5 deletes an
-- external-content row by the words it was indexed with, so the index never holds a title other
-- than the session's current one: a rename re-indexes the chat's messages, and a deleted
-- session's messages are re-indexed with no title before its delete cascades to them (in the
-- cascade the session row is already gone). The chat list's own search (chat_messages_fts) is
-- left as it is.

DROP TRIGGER messages_fts_insert;
DROP TRIGGER messages_fts_delete;
DROP TRIGGER messages_fts_update;
DROP TABLE messages_fts;
DROP VIEW messages_fts_src;

CREATE VIEW messages_fts_src AS
    SELECT m.id,
           CASE WHEN m.role = 'tool' THEN substr(m.content, 1, 8192) ELSE m.content END AS content,
           m.tool_name,
           m.tool_calls,
           (SELECT s.title FROM sessions s WHERE s.id = m.session_id) AS title
    FROM messages m;

CREATE VIRTUAL TABLE messages_fts USING fts5(
    content,
    tool_name,
    tool_calls,
    title,
    content = 'messages_fts_src',
    content_rowid = 'id'
);

CREATE TRIGGER messages_fts_insert AFTER INSERT ON messages BEGIN
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls,
        (SELECT title FROM sessions WHERE id = new.session_id)
    );
END;

-- Also fires for the messages a deleted session takes with it (ON DELETE CASCADE), by then
-- indexed with no title (messages_fts_session_delete).
CREATE TRIGGER messages_fts_delete AFTER DELETE ON messages BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls,
        (SELECT title FROM sessions WHERE id = old.session_id)
    );
END;

-- Only writes to indexed columns reindex: flipping active or compacted leaves the index alone.
CREATE TRIGGER messages_fts_update AFTER UPDATE OF content, tool_name, tool_calls, role, session_id
ON messages
WHEN old.content IS NOT new.content
    OR old.tool_name IS NOT new.tool_name
    OR old.tool_calls IS NOT new.tool_calls
    OR old.role IS NOT new.role
    OR old.session_id IS NOT new.session_id
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    VALUES (
        'delete',
        old.id,
        CASE WHEN old.role = 'tool' THEN substr(old.content, 1, 8192) ELSE old.content END,
        old.tool_name,
        old.tool_calls,
        (SELECT title FROM sessions WHERE id = old.session_id)
    );
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    VALUES (
        new.id,
        CASE WHEN new.role = 'tool' THEN substr(new.content, 1, 8192) ELSE new.content END,
        new.tool_name,
        new.tool_calls,
        (SELECT title FROM sessions WHERE id = new.session_id)
    );
END;

-- A title written or changed (the model's, the user's rename) re-indexes the chat's messages.
CREATE TRIGGER messages_fts_title AFTER UPDATE OF title ON sessions
WHEN old.title IS NOT new.title
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    SELECT 'delete',
           id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           old.title
    FROM messages WHERE session_id = old.id;
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    SELECT id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           new.title
    FROM messages WHERE session_id = new.id;
END;

-- Before a session goes, its messages lose its title in the index, so messages_fts_delete, which
-- no longer finds the session, deletes them by the words they hold then.
CREATE TRIGGER messages_fts_session_delete BEFORE DELETE ON sessions
WHEN old.title IS NOT NULL
BEGIN
    INSERT INTO messages_fts (messages_fts, rowid, content, tool_name, tool_calls, title)
    SELECT 'delete',
           id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           old.title
    FROM messages WHERE session_id = old.id;
    INSERT INTO messages_fts (rowid, content, tool_name, tool_calls, title)
    SELECT id,
           CASE WHEN role = 'tool' THEN substr(content, 1, 8192) ELSE content END,
           tool_name,
           tool_calls,
           NULL
    FROM messages WHERE session_id = old.id;
END;

-- Index every stored message with its chat's title.
INSERT INTO messages_fts (messages_fts) VALUES ('rebuild');
