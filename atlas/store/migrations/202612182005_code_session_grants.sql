-- Session-scoped approval allowlist and per-turn unsandboxed denial markers for Atlas Code.
CREATE TABLE IF NOT EXISTS code_session_grants (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    scope TEXT NOT NULL,
    pattern TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (session_id, scope, pattern)
);
CREATE INDEX IF NOT EXISTS idx_code_session_grants_session
    ON code_session_grants (session_id, scope);
