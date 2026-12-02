-- Each approved card Atlas checks before asking (a checked send, GLOSSARY.md): its latest try,
-- when it began and when it ended (Atlas stopped waiting for its answer; null while it is under
-- way or when the engine stopped during it), which a stamped send may still land up to
-- `checked_sends.LANDS_WITHIN` after; whether Atlas couldn't tell whether it went, so the user is
-- asked; and what a calendar change touches as it stood before the card's first try (JSON,
-- `connections.calendar.as_it_stands`; null for any other send and when Atlas couldn't read it),
-- so reading the meeting back tells the card's change from someone else's.
CREATE TABLE checked_tries (
    card_id TEXT PRIMARY KEY REFERENCES approvals(id) ON DELETE CASCADE,
    tried_at REAL NOT NULL,
    ended_at REAL,
    asks_user INTEGER NOT NULL DEFAULT 0 CHECK (asks_user IN (0, 1)),
    before_try TEXT
);
