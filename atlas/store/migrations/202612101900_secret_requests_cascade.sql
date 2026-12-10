-- Cascade-delete Secret requests with their session and task (`store.secret_requests`).
CREATE TABLE secret_requests_rebuilt (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL CHECK (state IN ('waiting', 'saved', 'declined', 'ended')),
    asked_at REAL NOT NULL,
    settled_at REAL
);

INSERT INTO secret_requests_rebuilt
    (rowid, id, session_id, tool_call_id, task_id, name, label, description, state, asked_at,
     settled_at)
SELECT rowid, id, session_id, tool_call_id, task_id, name, label, description, state, asked_at,
    settled_at
FROM secret_requests
WHERE session_id IN (SELECT id FROM sessions)
  AND (task_id IS NULL OR task_id IN (SELECT id FROM tasks));

DROP TABLE secret_requests;

PRAGMA legacy_alter_table = ON;
ALTER TABLE secret_requests_rebuilt RENAME TO secret_requests;
PRAGMA legacy_alter_table = OFF;

CREATE INDEX secret_requests_session ON secret_requests(session_id, asked_at);
CREATE INDEX secret_requests_by_task ON secret_requests(task_id);
