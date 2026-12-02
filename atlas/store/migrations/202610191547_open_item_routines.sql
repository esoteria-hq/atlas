-- The routines Atlas scheduled for an Open item (`routine_schedule` from that item's check, from
-- work that added or changed it, or naming it). Resolving the item stops them; `stopped_with` is
-- the resolution that did, at the item's resolving `stopped_revision`.
CREATE TABLE open_item_routines (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    routine_id TEXT NOT NULL REFERENCES routines(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    stopped_with TEXT CHECK (stopped_with IN ('fulfilled','dropped','not_applicable')),
    stopped_revision INTEGER,
    stopped_at REAL,
    PRIMARY KEY (item_id, routine_id)
);
CREATE INDEX open_item_routines_by_routine ON open_item_routines(routine_id);
