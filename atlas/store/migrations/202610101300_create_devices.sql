-- The rep's Devices that ever opened the device line, so Atlas can say which Mac to wake when the
-- one with an app switched on isn't reachable. Times are Unix seconds (REAL); `connectors` holds a
-- JSON list of the apps switched on there, as the Device last said.

CREATE TABLE devices (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    platform TEXT NOT NULL CHECK (platform IN ('macos', 'windows')),
    connectors TEXT NOT NULL DEFAULT '[]',
    last_seen REAL NOT NULL
);
