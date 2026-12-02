-- The session's Notepad: pages of Atlas's own notes, kept as rows rather than files so the server
-- keeps no writable folder (docs/adr/2026-10-14-the-notepad-lives-on-the-server.md); a page's
-- revision moves with every write. Deleting the session deletes its pages.
CREATE TABLE notepad_pages (
    session_id TEXT NOT NULL REFERENCES sessions (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    text TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0),
    updated_at REAL NOT NULL,
    PRIMARY KEY (session_id, name)
);
