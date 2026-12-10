-- Persistent profile-wide emergency stop state (singleton row id = 1); survives engine restarts
-- (atlas/store/emergency_stop.py).
CREATE TABLE emergency_stop (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    active INTEGER NOT NULL DEFAULT 0 CHECK (active IN (0, 1)),
    reason TEXT NOT NULL DEFAULT '',
    engaged_at REAL,
    engaged_by TEXT NOT NULL DEFAULT '',
    released_at REAL
);

INSERT OR IGNORE INTO emergency_stop (id, active, reason, engaged_at, engaged_by, released_at)
VALUES (1, 0, '', NULL, '', NULL);
