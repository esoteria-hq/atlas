-- An Outlook meeting's start, kept so Atlas wakes shortly before it (`graph_calendar_wakes`).
CREATE TABLE graph_calendar_wakes (
 connection_id TEXT NOT NULL REFERENCES connections(id) ON DELETE CASCADE,
 route TEXT NOT NULL,
 resource TEXT NOT NULL,
 starts_at REAL NOT NULL,
 source_version TEXT NOT NULL,
 emitted INTEGER NOT NULL DEFAULT 0 CHECK(emitted IN (0,1)),
 PRIMARY KEY(connection_id,route,resource)
);
