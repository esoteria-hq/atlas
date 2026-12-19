CREATE TABLE IF NOT EXISTS routine_source_health (
    routine_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    consecutive_blocks INTEGER NOT NULL DEFAULT 0,
    consecutive_transient INTEGER NOT NULL DEFAULT 0,
    backoff_until REAL,
    isolated_reason TEXT,
    last_auth_notice_at REAL,
    last_error TEXT,
    updated_at REAL NOT NULL,
    PRIMARY KEY (routine_id, source_key)
);

CREATE TABLE IF NOT EXISTS routine_watch_cursors (
    routine_id TEXT NOT NULL,
    source_key TEXT NOT NULL,
    cursor TEXT NOT NULL,
    last_page_count INTEGER NOT NULL DEFAULT 0,
    updated_at REAL NOT NULL,
    PRIMARY KEY (routine_id, source_key)
);
