CREATE TABLE subagent_model (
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
    effort TEXT CHECK (effort IN ('low', 'medium', 'high', 'max'))
);
