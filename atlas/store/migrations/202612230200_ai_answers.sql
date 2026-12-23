-- Which AI answers in a chat from a message on, where it isn't the one before: whose place it took
-- if the chat had none yet, and the AIs used up just then as a JSON object, each with when its limit
-- resets (null when it never said). What the chat shows is worked out from the rows whose message it
-- still has (`store.ai_changes`).
CREATE TABLE ai_answers (
    after_message_id INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ai TEXT NOT NULL,
    instead_of TEXT,
    used_up TEXT NOT NULL
);
CREATE INDEX ai_answers_by_session ON ai_answers(session_id);
