-- Turn-level git write-tree workspace snapshots for 1-click undo in Atlas Code.
CREATE TABLE IF NOT EXISTS code_turn_checkpoints (
    checkpoint_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    turn_index INTEGER NOT NULL,
    tree_sha TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_code_turn_checkpoints_session
    ON code_turn_checkpoints (session_id, created_at DESC);
