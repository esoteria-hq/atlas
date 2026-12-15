-- Zero-shared-vault @1Password brokered login request cards (metadata only; zero secrets).
CREATE TABLE IF NOT EXISTS onepassword_login_requests (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    goal TEXT NOT NULL,
    reason TEXT NOT NULL,
    requested_logins_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (
        status IN (
            'pending',
            'approved',
            'declined',
            'expired',
            'ended',
            'filling',
            'filled',
            'failed'
        )
    ),
    expires_at REAL NOT NULL,
    error_code TEXT,
    error_message TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS onepassword_login_requests_by_session
    ON onepassword_login_requests (session_id, created_at, id);

CREATE INDEX IF NOT EXISTS onepassword_login_requests_by_task
    ON onepassword_login_requests (task_id)
    WHERE task_id IS NOT NULL;
