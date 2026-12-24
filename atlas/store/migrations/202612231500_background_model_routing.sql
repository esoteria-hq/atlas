-- Upgrade background_model_key to support inherit, subscription, and provider modes
-- alongside per-slot reasoning effort (mirroring subagent_model).

CREATE TABLE background_model_key_new (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL DEFAULT 'provider' CHECK (mode IN ('inherit', 'subscription', 'provider')),
    subscription TEXT CHECK (subscription IS NULL OR subscription IN ('claude', 'chatgpt')),
    provider TEXT,
    model TEXT,
    sealed BLOB,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT,
    address TEXT,
    window_tokens INTEGER,
    acts INTEGER,
    sees INTEGER,
    effort TEXT CHECK (effort IS NULL OR effort IN ('low', 'medium', 'high', 'xhigh', 'max', 'ultra'))
);

INSERT INTO background_model_key_new (
    id, mode, subscription, provider, model, sealed, saved_at,
    refused_at, refused_said, address, window_tokens, acts, sees, effort
)
SELECT
    id, 'provider', NULL, provider, model, sealed, saved_at,
    refused_at, refused_said, address, window_tokens, acts, sees, NULL
FROM background_model_key;

DROP TABLE background_model_key;
ALTER TABLE background_model_key_new RENAME TO background_model_key;
PRAGMA incremental_vacuum;
