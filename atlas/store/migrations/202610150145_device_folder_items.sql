-- Folder checks retain bounded identities and fingerprints, never the file tree or text.
CREATE TABLE device_folder_items (
 watch_id TEXT NOT NULL REFERENCES device_source_watches(id) ON DELETE CASCADE,
 resource TEXT NOT NULL,
 version TEXT NOT NULL,
 fingerprint TEXT,
 size INTEGER NOT NULL,
 observed_at REAL NOT NULL,
 PRIMARY KEY(watch_id,resource)
);
