-- Every notice a receiver refused before reading anything (GLOSSARY: Rejected notice), with its
-- provider, route and reason, never its content; kept 7 days. And when each provider's last
-- notice was taken, for the alarm that a provider went silent
-- (.scratch/proactivity-explained/spec.md, At the door).
CREATE TABLE rejected_notices (
    id INTEGER PRIMARY KEY,
    provider TEXT NOT NULL,
    route TEXT NOT NULL,
    reason TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    status INTEGER NOT NULL,
    received_at REAL NOT NULL
);
CREATE INDEX rejected_notices_by_time ON rejected_notices(received_at);
CREATE TABLE notices_taken (
    provider TEXT PRIMARY KEY,
    last_at REAL NOT NULL,
    total INTEGER NOT NULL DEFAULT 0
);
