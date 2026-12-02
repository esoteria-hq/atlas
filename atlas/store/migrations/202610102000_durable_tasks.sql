CREATE TABLE tasks (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    instruction TEXT NOT NULL,
    trigger TEXT NOT NULL,
    toolset TEXT NOT NULL,
    parent_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    delegation_key TEXT UNIQUE,
    status TEXT NOT NULL CHECK(status IN ('ready','running','waiting','completed','failed','stopped')),
    wait_reason TEXT,
    result TEXT NOT NULL DEFAULT '',
    stop_requested INTEGER NOT NULL DEFAULT 0,
    owner TEXT,
    epoch INTEGER NOT NULL DEFAULT 0,
    lease_until REAL NOT NULL DEFAULT 0,
    iterations INTEGER NOT NULL DEFAULT 0,
    limit_usd REAL NOT NULL DEFAULT 5 CHECK(limit_usd > 0),
    spent_usd REAL NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE INDEX tasks_session ON tasks(session_id,created_at);
CREATE INDEX tasks_ready ON tasks(status,lease_until);
CREATE TABLE task_steps (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    name TEXT NOT NULL,
    arguments TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('started','completed','uncertain')),
    output TEXT,
    PRIMARY KEY(task_id,call_id)
);
