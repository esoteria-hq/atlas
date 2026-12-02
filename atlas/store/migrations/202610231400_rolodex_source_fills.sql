-- Each source's first fill as code last saw it done (atlas/api/rolodex_reading.py): the source's
-- name in log.md, when the connection it was done for was made (0 for the Mac's), and how many
-- `done` headings log.md had for it then. A source connected again is owed a fill until log.md
-- has one more `done` for it, whatever time the model wrote on the heading.
CREATE TABLE rolodex_source_fills (
    source TEXT PRIMARY KEY,
    connected_at REAL NOT NULL,
    dones INTEGER NOT NULL CHECK (dones > 0)
);
