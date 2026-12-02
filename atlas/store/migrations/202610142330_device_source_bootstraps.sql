-- Device assessment keeps scope revisions separate from reconnecting a transport line.
CREATE TABLE device_source_bootstraps (
 device_id TEXT PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
 connectors_json TEXT NOT NULL,
 revision INTEGER NOT NULL,
 scope_key TEXT NOT NULL
);
