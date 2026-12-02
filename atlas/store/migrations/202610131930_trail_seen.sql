-- The Trail rows the rep has seen on What Atlas did, by the row's id (atlas/store/trail_seen.py);
-- a newer row not here is raised until read. Rows older than a week count as seen, so a seen row
-- is kept only a little longer than that.
CREATE TABLE trail_seen (
    id TEXT PRIMARY KEY,
    seen_at REAL NOT NULL
);
