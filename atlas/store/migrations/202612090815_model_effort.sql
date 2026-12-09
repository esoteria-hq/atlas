-- User-chosen reasoning effort for interactive chats across subscriptions, API keys, and local servers.
CREATE TABLE model_effort (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    effort TEXT NOT NULL CHECK (effort IN ('low', 'medium', 'high', 'max')),
    updated_at REAL NOT NULL
);
