-- Each cloud computer that acknowledged the engine's move list, by its address: its old per-task,
-- Project and legacy folders are in its home folder, so the list is never sent to it again
-- (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).
CREATE TABLE home_move_ins (
    computer TEXT PRIMARY KEY,
    acknowledged_at REAL NOT NULL
);
