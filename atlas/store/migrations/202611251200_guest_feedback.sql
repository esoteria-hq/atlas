-- A guest's free week as this profile knows it, the asks Atlas made in it, and what the user told
-- Esoteria with Tell us (docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md).
-- The builder writes the week (`atlas guest-week`) and reads the feedback, as root.

-- One row once the builder says the user is an invited guest: when their free week started, and
-- when they paid for Atlas, after which no more asks are made.
CREATE TABLE guest_week (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    started_at REAL NOT NULL,
    paid_at REAL
);

-- Each ask Atlas made of the guest in its chat: its day of the week, the chat, and when.
CREATE TABLE guest_asks (
    day INTEGER PRIMARY KEY CHECK (day IN (2, 6)),
    session_id TEXT REFERENCES sessions (id) ON DELETE SET NULL,
    asked_at REAL NOT NULL
);

-- What the user wrote in Tell us.
CREATE TABLE feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    words TEXT NOT NULL,
    said_at REAL NOT NULL
);
