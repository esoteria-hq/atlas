-- Selected Device identities and cursor metadata never retain a local source mirror.
CREATE TABLE device_source_watches (
 id TEXT PRIMARY KEY,
 device_id TEXT NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
 connector TEXT NOT NULL,
 resource TEXT NOT NULL,
 enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),
 revision INTEGER NOT NULL,
 scope_key TEXT NOT NULL,
 version TEXT,
 native_fingerprint TEXT,
 vault_id TEXT,
 next_at REAL NOT NULL,
 last_observed_at REAL,
 problem TEXT,
 cursor TEXT,
 window_json TEXT,
 UNIQUE(device_id,connector,resource)
);
