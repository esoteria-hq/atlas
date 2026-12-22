-- Each coding program that worked in an Atlas Code chat keeps its own conversation. One row a
-- program, with how far into the chat it has read, so switching to another and back carries on
-- from where each stopped. An imported chat's row names the conversation it came from.
CREATE TABLE code_program_sessions (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    harness TEXT NOT NULL,
    program_session_id TEXT NOT NULL,
    seen_through INTEGER NOT NULL,
    updated_at REAL NOT NULL,
    PRIMARY KEY (session_id, harness)
) WITHOUT ROWID;

INSERT INTO code_program_sessions (session_id, harness, program_session_id, seen_through, updated_at)
SELECT
    session_id,
    CASE
        WHEN external_session_id LIKE 'import:claude:%' THEN 'claude_code'
        WHEN external_session_id LIKE 'import:codex:%' THEN 'codex'
        ELSE harness
    END,
    CASE
        WHEN external_session_id LIKE 'import:claude:%' THEN substr(external_session_id, 15)
        WHEN external_session_id LIKE 'import:codex:%' THEN substr(external_session_id, 14)
        ELSE external_session_id
    END,
    COALESCE((SELECT MAX(id) FROM messages WHERE messages.session_id = code_sessions.session_id), 0),
    updated_at
FROM code_sessions
WHERE external_session_id IS NOT NULL
AND (harness <> 'atlas' OR external_session_id LIKE 'import:claude:%'
     OR external_session_id LIKE 'import:codex:%');

ALTER TABLE code_sessions DROP COLUMN external_session_id;
