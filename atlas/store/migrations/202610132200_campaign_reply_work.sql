CREATE TABLE campaign_reply_work (
    event_id TEXT PRIMARY KEY REFERENCES campaign_events(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    quote TEXT NOT NULL,
    reason TEXT NOT NULL,
    draft_json TEXT,
    voice_key TEXT NOT NULL,
    task_id TEXT NOT NULL,
    updated_at REAL NOT NULL
);
