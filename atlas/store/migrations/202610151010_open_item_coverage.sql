-- Day-end reconciliation keeps which of an outcome's sources it could not read, from when, so a
-- partial pass is never a clean slate; a later successful read removes the row.
CREATE TABLE open_item_coverage (
 item_id TEXT NOT NULL,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 problem TEXT NOT NULL,
 since REAL NOT NULL,
 checked_at REAL NOT NULL,
 PRIMARY KEY (item_id, source, connection_id, resource)
);
-- One row per reconciliation occurrence whose evidence was read, so a resumed run reads it once.
CREATE TABLE open_item_reconciliations (
 task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
 item_id TEXT NOT NULL,
 read_at REAL NOT NULL,
 partial INTEGER NOT NULL CHECK (partial IN (0, 1))
);
