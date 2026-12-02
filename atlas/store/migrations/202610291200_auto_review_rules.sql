-- The user's Auto Review switch and rules (Settings → Auto-review), saved only by the user's click.
-- No switch row means on: a new profile has Auto Review on and no rules.
CREATE TABLE auto_review_switch (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled INTEGER NOT NULL CHECK (enabled IN (0, 1)),
    changed_at REAL NOT NULL
);
CREATE TABLE auto_review_rules (
    id TEXT PRIMARY KEY,
    text TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('allow_automatically', 'ask_first')),
    -- Where the user saved it: typed in Settings, Always allow on a card, an "Add rule?" card.
    source TEXT NOT NULL CHECK (source IN ('settings', 'card', 'chat')),
    created_at REAL NOT NULL
);
