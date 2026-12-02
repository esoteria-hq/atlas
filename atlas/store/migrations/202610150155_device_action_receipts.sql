-- Successful native actions retain identity/hash evidence, never local source content.
CREATE TABLE device_action_receipts (
 id TEXT PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
 connector TEXT NOT NULL,
 resource TEXT NOT NULL,
 kind TEXT NOT NULL,
 fingerprint TEXT,
 vault_id TEXT,
 tool_call_id TEXT NOT NULL,
 task_id TEXT,
 happened_at REAL NOT NULL
);
CREATE INDEX device_action_source ON device_action_receipts(device_id,connector,resource);
