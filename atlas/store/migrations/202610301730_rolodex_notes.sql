-- Rolodex notes (atlas/store/rolodex_notes.py): what a run that may not change Rolodex pages
-- heard about a person, company or group, left for the next reading, which applies it or
-- rejects it with why (.scratch/atlas-memory/spec.md, The Rolodex).
CREATE TABLE rolodex_notes (
    id TEXT PRIMARY KEY,
    -- Whom it is about: a page's path, or a name when Atlas found no page.
    about TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('person', 'company', 'group')),
    claim TEXT NOT NULL,
    -- The exact words the claim came from, and where they were (an email, a message, a chat).
    words TEXT NOT NULL,
    source TEXT NOT NULL,
    -- Who left it: a run the user's own words started, the memory upkeep from the user's words,
    -- or a run someone else's message started.
    left_by TEXT NOT NULL CHECK (left_by IN ('users_run', 'upkeep', 'outside_run')),
    session_id TEXT,
    task_id TEXT,
    left_at REAL NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'applied', 'rejected')),
    -- The reading's reason, the reading's task and when it settled the note.
    why TEXT,
    settled_by TEXT,
    settled_at REAL
);
CREATE INDEX rolodex_notes_pending ON rolodex_notes (status, left_at);
