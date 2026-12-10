-- Deterministic proactivity cooldown and attention budget for unsolicited offers:
-- records each surfaced unsolicited offer and its resolution, plus declined topics that remain
-- suppressed until the user explicitly reopens them.
CREATE TABLE attention_offers (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL UNIQUE,
    topic_key TEXT NOT NULL,
    topic_label TEXT NOT NULL DEFAULT '',
    offered_at REAL NOT NULL,
    outcome TEXT NOT NULL DEFAULT 'unanswered'
        CHECK (outcome IN ('unanswered', 'acted', 'declined')),
    resolved_at REAL,
    reason TEXT NOT NULL DEFAULT '',
    cooldown_cleared_at REAL
);

CREATE INDEX idx_attention_offers_offered_at ON attention_offers(offered_at);
CREATE INDEX idx_attention_offers_outcome_at ON attention_offers(outcome, offered_at);
CREATE INDEX idx_attention_offers_topic ON attention_offers(topic_key);

CREATE TABLE attention_suppressed_topics (
    topic_key TEXT PRIMARY KEY,
    topic_label TEXT NOT NULL DEFAULT '',
    declined_at REAL NOT NULL,
    source_task_id TEXT,
    reopened_at REAL
);

CREATE INDEX idx_attention_suppressed_active ON attention_suppressed_topics(reopened_at);
