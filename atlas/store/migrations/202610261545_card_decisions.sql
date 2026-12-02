CREATE TABLE approval_decisions (
    id TEXT PRIMARY KEY,
    card_id TEXT NOT NULL REFERENCES approvals(id) ON DELETE CASCADE,
    request TEXT NOT NULL,
    accepted_at REAL NOT NULL
);
