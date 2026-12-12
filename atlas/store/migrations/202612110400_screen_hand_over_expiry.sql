-- Record when a screen hand-over opened so unanswered take-overs expire after 24 hours,
-- and widen screen_endings to record expired asks.
ALTER TABLE screen_hand_overs ADD COLUMN opened_at REAL NOT NULL DEFAULT 0;

CREATE TABLE screen_endings_rebuilt (
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    ask TEXT NOT NULL,
    ending TEXT NOT NULL CHECK(ending IN ('done', 'skipped', 'closed', 'expired')),
    ended_at REAL NOT NULL,
    PRIMARY KEY(session_id, ask)
);
INSERT INTO screen_endings_rebuilt (session_id, ask, ending, ended_at)
SELECT session_id, ask, ending, ended_at
FROM screen_endings;
DROP TABLE screen_endings;
ALTER TABLE screen_endings_rebuilt RENAME TO screen_endings;
