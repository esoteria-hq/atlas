-- A span of a source's changes a reader could not read (GLOSSARY: Gap): a lost sync, an expired
-- token, a subscription that lapsed, with its start and end, why, and whether it was recovered.
-- Kept 90 days; gone with its connection (.scratch/proactivity-explained/spec.md, Gaps).
CREATE TABLE gaps (
    id INTEGER PRIMARY KEY,
    connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,
    source TEXT NOT NULL,
    resource TEXT NOT NULL,
    from_at REAL NOT NULL,
    to_at REAL NOT NULL,
    cause TEXT NOT NULL,
    recovered TEXT NOT NULL CHECK (recovered IN ('yes', 'partly', 'no')),
    recorded_at REAL NOT NULL
);
CREATE INDEX gaps_by_time ON gaps(recorded_at);
