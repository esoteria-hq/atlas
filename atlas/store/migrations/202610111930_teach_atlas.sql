CREATE TABLE demonstrations (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    task_id TEXT NOT NULL,
    epoch INTEGER NOT NULL,
    goal TEXT NOT NULL,
    state TEXT NOT NULL,
    started_at REAL NOT NULL,
    deadline REAL NOT NULL,
    detail TEXT,
    partial INTEGER NOT NULL DEFAULT 0,
    evidence TEXT NOT NULL DEFAULT '{}',
    draft TEXT NOT NULL DEFAULT '',
    save_intent TEXT NOT NULL DEFAULT '{}',
    proposal_id TEXT,
    proposal_version TEXT,
    proposal_content TEXT,
    saved_skill_id TEXT,
    saved_version TEXT,
    cleanup_pending INTEGER NOT NULL DEFAULT 0,
    test_task_id TEXT,
    test_session_id TEXT
);
CREATE INDEX demonstrations_session ON demonstrations(session_id, started_at);
