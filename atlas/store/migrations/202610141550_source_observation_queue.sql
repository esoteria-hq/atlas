-- Source cursors advance only with persisted observations; admission survives queue saturation.
ALTER TABLE proactive_observations ADD COLUMN origin_kind TEXT NOT NULL DEFAULT 'event';
ALTER TABLE proactive_observations ADD COLUMN admitted INTEGER NOT NULL DEFAULT 1 CHECK (admitted IN (0,1));
CREATE TABLE source_positions (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 product TEXT NOT NULL,
 marker TEXT,
 cursor TEXT,
 next_at REAL NOT NULL DEFAULT 0,
 last_observed_at REAL,
 problem TEXT,
 PRIMARY KEY(connection_id,product)
);
CREATE TABLE source_bootstraps (
 connection_id TEXT PRIMARY KEY REFERENCES connections(id) ON DELETE CASCADE,
 grants TEXT NOT NULL
);
