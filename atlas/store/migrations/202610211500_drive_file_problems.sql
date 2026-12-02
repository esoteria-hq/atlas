-- Why a published spreadsheet, document or deck isn't in the Atlas folder of the rep's drive: its
-- placement failed (needs_reconnect, not_connected, too_big, refused), or the Atlas folder was
-- shared, so it went to the top of the drive instead (folder_shared)
-- (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md).
CREATE TABLE drive_file_problems (
    published_file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    problem TEXT NOT NULL CHECK(
        problem IN ('needs_reconnect', 'not_connected', 'too_big', 'refused', 'folder_shared')
    ),
    noted_at REAL NOT NULL
);
