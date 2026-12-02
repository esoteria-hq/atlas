-- The user's word on their own coding agents (atlas/store/coding_agent_choices.py): where each
-- runs, the cloud computer or their Mac, and whether one is their default coding agent ("always
-- use my Claude Code"). No row: never said, and Atlas's coding agent is the default.
CREATE TABLE coding_agent_choices (
    agent TEXT PRIMARY KEY CHECK (agent IN ('claude_code', 'codex')),
    place TEXT CHECK (place IN ('cloud_computer', 'mac')),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0, 1)),
    chosen_at REAL NOT NULL
);
