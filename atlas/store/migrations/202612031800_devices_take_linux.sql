-- A Linux computer says it is one on the device line (it said "windows" before Atlas shipped a
-- Linux app), so the platform takes 'linux'. SQLite changes a CHECK only by rebuilding the table;
-- every column and row is kept.
CREATE TABLE devices_rebuilt (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('macos', 'windows', 'linux')),
    connectors TEXT NOT NULL DEFAULT '[]',
    last_seen REAL NOT NULL,
    timezone TEXT,
    timezone_since REAL,
    signed_in_as TEXT,
    mac_route INTEGER NOT NULL DEFAULT 0
);
INSERT INTO devices_rebuilt
    (id, name, platform, connectors, last_seen, timezone, timezone_since, signed_in_as, mac_route)
SELECT id, name, platform, connectors, last_seen, timezone, timezone_since, signed_in_as, mac_route
FROM devices;
DROP TABLE devices;
ALTER TABLE devices_rebuilt RENAME TO devices;
