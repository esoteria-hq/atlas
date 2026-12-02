-- The conversations each root task of Atlas's own work acted on (drafted, sent or saved a reply
-- in, changed): what it works on beside its card's item, its thread and the items it reached, so
-- other work on those threads waits for it, and it for theirs
-- (docs/adr/2026-11-15-one-run-per-open-item.md). A thread is named as the app's change names
-- it (`observations.thread_of`). A new table only, so the release before still runs on this
-- database.
CREATE TABLE thread_touches (
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    thread TEXT NOT NULL,
    PRIMARY KEY (task_id, connection_id, thread)
);
CREATE INDEX thread_touches_by_thread ON thread_touches(connection_id, thread);
