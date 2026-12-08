CREATE TABLE background_model_key (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    sealed BLOB NOT NULL,
    saved_at REAL NOT NULL,
    refused_at REAL,
    refused_said TEXT,
    address TEXT,
    window_tokens INTEGER,
    acts INTEGER,
    sees INTEGER
);
