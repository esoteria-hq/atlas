-- The zone each website Device's browser clock was last in (`rep.clock`), so the rep's time zone
-- moves only when that browser's own zone changes, as a computer's does on the device line. Keyed
-- by the gateway's Device id; times are Unix seconds (REAL).
CREATE TABLE website_clocks (
    device_id TEXT PRIMARY KEY,
    timezone TEXT NOT NULL,
    since REAL NOT NULL
);
