-- Open items as OPEN_ITEMS.md and CLOSED_ITEMS.md (.scratch/proactivity/spec.md): a real
-- deadline, the reason for an item's next check, and the lines code keeps on each block (the
-- decisions already asked, what the user was already told), keyed so writing one twice keeps one.
ALTER TABLE open_items ADD COLUMN deadline REAL;
ALTER TABLE open_items ADD COLUMN check_reason TEXT NOT NULL DEFAULT '';
CREATE TABLE open_item_notes (
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK(kind IN ('asked','told')),
    key TEXT NOT NULL,
    at REAL NOT NULL,
    line TEXT NOT NULL,
    PRIMARY KEY(item_id, kind, key)
);
