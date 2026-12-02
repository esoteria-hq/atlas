CREATE TABLE call_allowances (
    id TEXT PRIMARY KEY,
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    amount REAL NOT NULL CHECK(amount>=0),
    status TEXT NOT NULL CHECK(status IN ('reserved','billed','uncertain')),
    created_at REAL NOT NULL,
    actual_usd REAL,
    settled_at REAL
);
