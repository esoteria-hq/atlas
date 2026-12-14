-- Expand reasoning effort CHECK constraints to store native subscription effort levels
-- (xhigh, ultra) alongside low, medium, high, and max.

CREATE TABLE model_effort_new (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    effort TEXT NOT NULL CHECK (effort IN ('low', 'medium', 'high', 'xhigh', 'max', 'ultra')),
    updated_at REAL NOT NULL
);
INSERT INTO model_effort_new (id, effort, updated_at)
SELECT id, effort, updated_at FROM model_effort;
DROP TABLE model_effort;
ALTER TABLE model_effort_new RENAME TO model_effort;

CREATE TABLE subagent_model_new (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL CHECK (mode IN ('subscription', 'provider')),
    subscription TEXT CHECK (subscription IN ('claude', 'chatgpt')),
    provider TEXT,
    model TEXT NOT NULL,
    sealed BLOB,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT,
    address TEXT,
    window_tokens INTEGER,
    acts INTEGER,
    sees INTEGER,
    effort TEXT CHECK (effort IN ('low', 'medium', 'high', 'xhigh', 'max', 'ultra'))
);
INSERT INTO subagent_model_new (
    id, mode, subscription, provider, model, sealed, saved_at,
    refused_at, refused_said, address, window_tokens, acts, sees, effort
)
SELECT
    id, mode, subscription, provider, model, sealed, saved_at,
    refused_at, refused_said, address, window_tokens, acts, sees, effort
FROM subagent_model;
DROP TABLE subagent_model;
ALTER TABLE subagent_model_new RENAME TO subagent_model;
