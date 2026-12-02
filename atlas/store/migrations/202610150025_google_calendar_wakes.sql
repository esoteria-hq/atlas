-- Only upcoming selected event identities and times are retained for preparation wakes.
CREATE TABLE google_calendar_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 route TEXT NOT NULL,
 calendar_id TEXT NOT NULL,
 event_id TEXT NOT NULL,
 starts_at REAL NOT NULL,
 source_version TEXT NOT NULL,
 emitted INTEGER NOT NULL DEFAULT 0 CHECK(emitted IN (0,1)),
 PRIMARY KEY(connection_id,route,calendar_id,event_id)
);
