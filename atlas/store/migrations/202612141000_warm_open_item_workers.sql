CREATE TABLE IF NOT EXISTS open_item_context_sources (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    resource TEXT NOT NULL,
    label TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    PRIMARY KEY (item_id, source, connection_id, resource)
);

CREATE INDEX IF NOT EXISTS idx_open_item_context_sources_lookup
    ON open_item_context_sources(source, connection_id, resource);

CREATE TABLE IF NOT EXISTS open_item_context_updates (
    id TEXT PRIMARY KEY,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    observation_id TEXT NOT NULL REFERENCES proactive_observations(id) ON DELETE CASCADE,
    source TEXT NOT NULL,
    connection_id TEXT NOT NULL,
    resource TEXT NOT NULL,
    summary TEXT NOT NULL,
    delivered_to_task_id TEXT,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_open_item_context_updates_pending
    ON open_item_context_updates(item_id, delivered_to_task_id, created_at);

CREATE TABLE IF NOT EXISTS observation_handbacks (
    id TEXT PRIMARY KEY,
    observation_id TEXT NOT NULL,
    from_task_id TEXT NOT NULL,
    from_item_id TEXT,
    from_session_id TEXT NOT NULL,
    to_observation_id TEXT,
    reason TEXT NOT NULL,
    topic_summary TEXT NOT NULL,
    also_relevant INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_observation_handbacks_task
    ON observation_handbacks(from_task_id, observation_id);
