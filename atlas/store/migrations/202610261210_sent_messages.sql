-- Each message the user sent under the desktop's own id (prompt.submit's client_message_id),
-- with how it landed, so the same id sent again is not run twice (atlas/store/sent_messages.py).
CREATE TABLE sent_messages (
    session_id TEXT NOT NULL,
    client_message_id TEXT NOT NULL,
    message_id INTEGER NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('streaming', 'redirected', 'steered')),
    PRIMARY KEY (session_id, client_message_id)
);
CREATE INDEX sent_messages_by_message ON sent_messages (message_id);
