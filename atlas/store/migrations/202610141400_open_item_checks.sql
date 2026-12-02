-- Internal continuations use the existing routine scheduler without creating Routines tiles.
CREATE TABLE open_item_checks (
 item_id TEXT PRIMARY KEY REFERENCES open_items(id),
 routine_id TEXT NOT NULL UNIQUE REFERENCES routines(id),
 item_revision INTEGER NOT NULL
);
