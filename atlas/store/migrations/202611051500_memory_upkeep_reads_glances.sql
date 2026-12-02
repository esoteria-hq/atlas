-- The memory upkeep's own read-to mark over Glances (atlas/store/memory_upkeep.py): the `seq` of the
-- last Glance it has learned from, so a restart neither skips nor rereads one; the Rolodex reading
-- keeps a mark of its own (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md). No row: none read.
CREATE TABLE memory_upkeep_glances (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    read_to INTEGER NOT NULL,
    read_at REAL NOT NULL
);
