-- The one-time look over the Open items carried into OPEN_ITEMS.md (.scratch/proactivity/spec.md,
-- "The move"): the run that did it and whether its card was made, so it happens once a profile.
CREATE TABLE open_items_cleanup (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    task_id TEXT,
    started_at REAL NOT NULL,
    reported INTEGER NOT NULL DEFAULT 0 CHECK (reported IN (0, 1))
);
