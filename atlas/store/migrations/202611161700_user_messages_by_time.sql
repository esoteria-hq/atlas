-- What the user wrote in a session in time order, so `atlas trace list --grep` reads only the
-- messages sent while each run went (a correction steered into it) instead of its whole session.
CREATE INDEX user_messages_by_time ON messages(session_id, created_at) WHERE role = 'user';
