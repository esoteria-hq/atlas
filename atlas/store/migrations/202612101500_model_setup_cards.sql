CREATE TABLE model_setup_cards (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    capability TEXT NOT NULL CHECK (capability IN ('image', 'video', 'audio')),
    why TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'waiting' CHECK (state IN ('waiting', 'configured', 'not_now')),
    asked_at REAL NOT NULL,
    settled_at REAL,
    configured_label TEXT NOT NULL DEFAULT '',
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    instruction_revision TEXT,
    UNIQUE (session_id, tool_call_id)
);

CREATE INDEX idx_model_setup_cards_session ON model_setup_cards(session_id, asked_at);
CREATE INDEX idx_model_setup_cards_waiting ON model_setup_cards(state, capability);
