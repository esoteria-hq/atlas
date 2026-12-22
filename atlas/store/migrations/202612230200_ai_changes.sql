-- Which AI last answered in a chat, and each place in it where another took over: after which
-- message, whose place it took, and that one's limit when that is why.
CREATE TABLE answering_ai (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    ai TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE ai_changes (
    after_message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ai TEXT NOT NULL,
    before TEXT NOT NULL,
    at_its_limit INTEGER NOT NULL,
    until REAL
);
CREATE INDEX ai_changes_by_session ON ai_changes(session_id);
