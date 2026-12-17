-- The latest usage windows the user's ChatGPT (Codex) or Claude (Claude Code) plan reported, one
-- row per window, so the composer's usage ring shows how much of each is used and when it resets.
CREATE TABLE subscription_limits (
    subscription TEXT NOT NULL CHECK (subscription IN ('chatgpt', 'claude')),
    window_key TEXT NOT NULL,
    label TEXT NOT NULL,
    used_percent REAL NOT NULL CHECK (used_percent >= 0 AND used_percent <= 100),
    resets_at REAL,
    level TEXT NOT NULL CHECK (level IN ('ok', 'warning', 'reached')),
    window_minutes INTEGER,
    updated_at REAL NOT NULL,
    PRIMARY KEY (subscription, window_key)
) WITHOUT ROWID;
