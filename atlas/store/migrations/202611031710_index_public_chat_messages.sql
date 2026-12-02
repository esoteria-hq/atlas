-- The chat list searches only public words; the model keeps its full messages_fts index.
CREATE VIEW chat_messages_search_src AS
WITH sources AS (
    SELECT m.*,
        (SELECT call.value FROM messages AS assistant, json_each(assistant.tool_calls) AS call
         WHERE assistant.session_id = m.session_id AND assistant.id < m.id
           AND assistant.role = 'assistant'
           AND json_extract(assistant.chat_display_metadata, '$.private') = 1
           AND json_extract(call.value, '$.call_id') = m.tool_call_id
         ORDER BY assistant.id DESC LIMIT 1) AS private_call
    FROM messages AS m
), sends AS (
    SELECT *, CASE
        WHEN json_extract(private_call, '$.name') = 'SendToUser'
            THEN json_extract(private_call, '$.arguments')
        WHEN json_extract(private_call, '$.name') IN ('CallDynamicTool', 'tool_call')
             AND json_valid(json_extract(private_call, '$.arguments')) THEN
            CASE WHEN coalesce(
                json_extract(json_extract(private_call, '$.arguments'), '$.toolName'),
                json_extract(json_extract(private_call, '$.arguments'), '$.name')
            ) = 'SendToUser'
                THEN json_extract(json_extract(private_call, '$.arguments'), '$.arguments')
            END
        END AS send_arguments
    FROM sources
)
SELECT id,
    CASE
        WHEN json_extract(display_metadata, '$.hidden') = 1 THEN ''
        WHEN role = 'assistant' AND json_extract(chat_display_metadata, '$.private') = 1
            THEN CASE WHEN json_extract(chat_display_metadata, '$.sent') = 1
                      THEN content ELSE '' END
        WHEN role = 'tool' AND private_call IS NOT NULL THEN
            CASE WHEN json_extract(display_metadata, '$.ok') = 1
                      AND json_valid(send_arguments)
                 THEN CASE WHEN coalesce(json_extract(send_arguments, '$.type'), 'text')
                            IN ('text', 'attachment')
                           THEN coalesce(json_extract(send_arguments, '$.content'), '')
                           ELSE '' END
                 ELSE '' END
        WHEN role = 'tool' THEN substr(content, 1, 8192)
        ELSE content
    END AS content
FROM sends;

CREATE VIRTUAL TABLE chat_messages_fts USING fts5(content);
INSERT INTO chat_messages_fts (rowid, content) SELECT id, content FROM chat_messages_search_src;

CREATE TRIGGER chat_messages_fts_insert AFTER INSERT ON messages BEGIN
    INSERT INTO chat_messages_fts (rowid, content)
        SELECT id, content FROM chat_messages_search_src WHERE id = new.id;
END;

CREATE TRIGGER chat_messages_fts_delete AFTER DELETE ON messages BEGIN
    DELETE FROM chat_messages_fts WHERE rowid = old.id;
END;

CREATE TRIGGER chat_messages_fts_update
AFTER UPDATE OF content, tool_calls, role, display_metadata, chat_display_metadata, tool_call_id
ON messages BEGIN
    DELETE FROM chat_messages_fts WHERE rowid = old.id;
    INSERT INTO chat_messages_fts (rowid, content)
        SELECT id, content FROM chat_messages_search_src WHERE id = new.id;
END;

-- Rewriting a call also rewrites the public words its result projects.
CREATE TRIGGER chat_messages_fts_calls_update AFTER UPDATE OF tool_calls ON messages
WHEN old.tool_calls IS NOT new.tool_calls BEGIN
    DELETE FROM chat_messages_fts;
    INSERT INTO chat_messages_fts (rowid, content) SELECT id, content FROM chat_messages_search_src;
END;
