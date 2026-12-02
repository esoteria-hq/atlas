-- Each routine's task folder in the cloud computer's home folder (`routines/<name>`), named when
-- the routine is created (or on its next run, for one saved before) and reused by every run, so
-- a rename doesn't move its files. Kept when the routine is deleted: its files stay, so its name
-- stays taken (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).
CREATE TABLE routine_folders (
    folder TEXT PRIMARY KEY COLLATE NOCASE,
    routine_id TEXT NOT NULL UNIQUE,
    named_at REAL NOT NULL
);
