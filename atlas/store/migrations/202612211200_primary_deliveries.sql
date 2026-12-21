CREATE TABLE primary_deliveries (
    task_id TEXT PRIMARY KEY REFERENCES execution_cards(task_id) ON DELETE CASCADE,
    teammate_id TEXT NOT NULL REFERENCES teammates(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id INTEGER NOT NULL,
    delivered_at REAL NOT NULL
);

CREATE INDEX idx_primary_deliveries_session
    ON primary_deliveries(session_id, message_id);
