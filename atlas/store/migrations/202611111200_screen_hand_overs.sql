-- Each chat's hand-over, from Take over or Send it myself until the user's Hand back: whether
-- they hold its cloud computer and for which task, and the website cards they chose to send
-- themselves (a JSON list, oldest first), kept so an engine restart keeps them
-- (atlas/store/screen_hand_overs.py).
CREATE TABLE screen_hand_overs (
    session_id TEXT PRIMARY KEY REFERENCES sessions(id) ON DELETE CASCADE,
    holding INTEGER NOT NULL CHECK(holding IN (0, 1)),
    task_id TEXT,
    asks TEXT NOT NULL DEFAULT '[]'
);
