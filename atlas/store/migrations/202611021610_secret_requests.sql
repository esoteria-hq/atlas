-- Secret requests (`store.secret_requests`): a chat's ask for a secret for the cloud computer's
-- commands, and how it ended. The value the user types never reaches this table.
CREATE TABLE secret_requests (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    tool_call_id TEXT NOT NULL,
    task_id TEXT,
    name TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL,
    asked_at REAL NOT NULL,
    settled_at REAL
);
CREATE INDEX secret_requests_session ON secret_requests(session_id, asked_at);
