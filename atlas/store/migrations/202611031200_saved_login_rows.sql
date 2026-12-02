-- A saved-login row (GLOSSARY: Saved-login row): a chat filling a login from the Vault or a
-- password manager, or asking first for a website a Vault login isn't saved for. The row holds
-- what it shows and how it ended, never a value: the username is read from the Vault when shown
-- (atlas/store/saved_login_rows.py).
CREATE TABLE saved_login_rows (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    tool_call_id TEXT NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE,
    source TEXT NOT NULL CHECK (source IN ('vault', '1password', 'bitwarden')),
    -- The Vault login filled; null for a password manager's.
    vault_entry TEXT,
    -- The page's origin, the login's name as the user knows it, and, on an ask, the origins it
    -- was saved for (JSON) and the fill the model asked for: each field's fill reference and
    -- target (JSON), never a value.
    origin TEXT NOT NULL,
    title TEXT NOT NULL,
    saved_for TEXT NOT NULL DEFAULT '[]',
    fields TEXT NOT NULL DEFAULT '[]',
    state TEXT NOT NULL
        CHECK (state IN ('asking', 'filling', 'filled', 'failed', 'declined', 'ended')),
    reason TEXT NOT NULL DEFAULT '',
    asked_at REAL NOT NULL,
    settled_at REAL,
    UNIQUE (session_id, tool_call_id)
);
CREATE INDEX saved_login_rows_by_session ON saved_login_rows(session_id);
