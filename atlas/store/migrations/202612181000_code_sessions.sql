-- Atlas Code workspace sessions: binds a session to a repository or worktree,
-- approval mode, optional reviewer (advisor) model, mid-turn model override, and step budget.
CREATE TABLE IF NOT EXISTS code_sessions (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    workspace_root TEXT NOT NULL,
    device_id TEXT,
    branch TEXT,
    repo TEXT,
    approval_mode TEXT NOT NULL DEFAULT 'ask' CHECK (approval_mode IN ('plan', 'ask', 'auto')),
    advisor_model TEXT,
    model_override TEXT,
    step_budget INTEGER NOT NULL DEFAULT 90,
    updated_at REAL NOT NULL
);
