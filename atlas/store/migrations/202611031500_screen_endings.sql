-- How each step Atlas asked the user for on the cloud computer ended (done, skipped, closed),
-- under the chat that shows its card, so the card's settled line survives a reload
-- (atlas/store/screen_endings.py).
CREATE TABLE screen_endings (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ask TEXT NOT NULL,
    ending TEXT NOT NULL CHECK(ending IN ('done', 'skipped', 'closed')),
    ended_at REAL NOT NULL,
    PRIMARY KEY(session_id, ask)
);
