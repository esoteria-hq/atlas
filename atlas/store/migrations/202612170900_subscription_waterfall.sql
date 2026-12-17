CREATE TABLE subscription_backup (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    name TEXT NOT NULL CHECK (name IN ('claude', 'chatgpt')),
    chosen_at REAL NOT NULL,
    token BLOB CHECK (token IS NULL OR name = 'claude'),
    version TEXT CHECK (version IS NULL OR name = 'chatgpt'),
    atlas_sign_in INTEGER NOT NULL DEFAULT 0,
    model TEXT
);

CREATE TABLE subscription_cooldown (
    name TEXT PRIMARY KEY CHECK (name IN ('claude', 'chatgpt')),
    limited_at REAL NOT NULL,
    resets_at REAL,
    reason TEXT NOT NULL
);

CREATE TABLE subscription_paid_fallback (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    approved_at REAL NOT NULL,
    until_at REAL NOT NULL
);
