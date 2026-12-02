-- Whether a meeting's write-up updates the deal in the user's CRM (atlas/store/brief_notes.py,
-- docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md): on until the user switches it
-- off in chat. No row means on; once they switch it, the one row holds their latest choice.
-- A table of its own, which the release before never reads.
CREATE TABLE write_up_crm (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    updates INTEGER NOT NULL CHECK (updates IN (0, 1)),
    at REAL NOT NULL
);
