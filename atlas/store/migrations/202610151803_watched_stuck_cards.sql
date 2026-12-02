-- The engine's own Stuck cards for what it watches itself (a connection Atlas lost access to or
-- stopped observing, the calendar meeting briefs need), one open card for each thing by its key:
-- when it first went wrong, and its card (`atlas/store/watched_stuck_cards.py`).
CREATE TABLE watched_stuck_cards (
    key TEXT PRIMARY KEY,
    since REAL NOT NULL,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL
);
