-- Watertight open_items support tables: structured multi-step checklists, attempt log,
-- cached embedding vectors, and watch health for stuck/overdue escalation.
CREATE TABLE IF NOT EXISTS open_item_steps (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'open' CHECK(status IN ('open', 'done', 'blocked')),
    note TEXT NOT NULL DEFAULT '',
    updated_at REAL NOT NULL,
    PRIMARY KEY (item_id, step_id)
);

CREATE INDEX IF NOT EXISTS open_item_steps_by_item
    ON open_item_steps (item_id, position);

CREATE TABLE IF NOT EXISTS open_item_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    outcome TEXT NOT NULL CHECK(outcome IN ('progressed', 'no_progress', 'blocked', 'failed')),
    evidence TEXT NOT NULL DEFAULT '',
    task_id TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS open_item_attempts_by_item
    ON open_item_attempts (item_id, created_at DESC, id DESC);

CREATE TABLE IF NOT EXISTS open_item_embeddings (
    item_id TEXT PRIMARY KEY REFERENCES open_items(id) ON DELETE CASCADE,
    text_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL,
    vector BLOB NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS open_item_watch_health (
    item_id TEXT PRIMARY KEY REFERENCES open_items(id) ON DELETE CASCADE,
    checks_without_progress INTEGER NOT NULL DEFAULT 0,
    last_progress_at REAL,
    last_checked_at REAL,
    escalated_at REAL,
    escalation_reason TEXT NOT NULL DEFAULT ''
);
