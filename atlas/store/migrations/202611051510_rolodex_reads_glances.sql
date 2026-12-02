-- The Rolodex reads Glances (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md): a reading of
-- kind `glances`, which the day's spending limit neither pays for nor caps, keeps in `glances_to`
-- the `seq` of the last Glance it was handed, and rolodex_glances_read is how far the readings
-- have read Glances: the furthest `glances_to` of one that completed, kept here so the mark
-- outlives the reading's task. SQLite changes a CHECK only by rebuilding the table; the rebuild
-- keeps every column the readings' migrations gave it.
CREATE TABLE rolodex_readings_rebuilt (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('first_fill', 'nightly', 'documents', 'upload', 'glances')),
    task_id TEXT REFERENCES tasks(id) ON DELETE SET NULL,
    day TEXT NOT NULL,
    started_at REAL NOT NULL,
    mac_on_line INTEGER NOT NULL DEFAULT 0,
    noted INTEGER NOT NULL DEFAULT 0,
    uploads TEXT NOT NULL DEFAULT '[]',
    owed TEXT,
    glances_to INTEGER
);
INSERT INTO rolodex_readings_rebuilt (
    id, kind, task_id, day, started_at, mac_on_line, noted, uploads, owed
)
SELECT id, kind, task_id, day, started_at, mac_on_line, noted, uploads, owed
FROM rolodex_readings;
DROP TABLE rolodex_readings;
ALTER TABLE rolodex_readings_rebuilt RENAME TO rolodex_readings;
CREATE INDEX rolodex_readings_by_kind ON rolodex_readings (kind, day);

CREATE TABLE rolodex_glances_read (
    one INTEGER PRIMARY KEY CHECK (one = 1),
    read_to INTEGER NOT NULL
);
