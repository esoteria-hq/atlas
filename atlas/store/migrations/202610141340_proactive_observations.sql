-- Normalized observations retain admission independently of communication and resolution.
CREATE TABLE proactive_observations (
 id TEXT PRIMARY KEY,
 source TEXT NOT NULL,
 connection_id TEXT NOT NULL,
 resource TEXT NOT NULL,
 version TEXT NOT NULL,
 occurred_at REAL NOT NULL,
 received_at REAL NOT NULL,
 context_json TEXT NOT NULL,
 task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
 UNIQUE(source,connection_id,resource,version)
);
ALTER TABLE execution_cards ADD COLUMN communication TEXT;
