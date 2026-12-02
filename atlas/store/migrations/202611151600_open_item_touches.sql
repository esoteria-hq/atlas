-- The Open items each root task of Atlas's own work reached (read, cited, wrote, joined or
-- withdrew a card of): what it works on beside its card's item and its thread, so other work on
-- those items waits for it, and it for theirs (docs/adr/2026-11-15-one-run-per-open-item.md).
-- A new table only, so the release before still runs on this database.
CREATE TABLE open_item_touches (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    item_id TEXT NOT NULL REFERENCES open_items(id) ON DELETE CASCADE,
    PRIMARY KEY (task_id, item_id)
);
CREATE INDEX open_item_touches_by_item ON open_item_touches(item_id);
