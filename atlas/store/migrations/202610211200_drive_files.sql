-- A published file's Drive file, the rep's own file in their Atlas folder, and each account's
-- Atlas folder, found again by its id (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md).
-- Versions published within one piece of work share their Drive file.
CREATE TABLE drive_files (
    published_file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    provider TEXT NOT NULL CHECK(provider IN ('google', 'microsoft')),
    account TEXT NOT NULL,
    file_id TEXT NOT NULL,
    folder_id TEXT NOT NULL,
    kind TEXT NOT NULL CHECK(
        kind IN ('google_sheet', 'google_doc', 'google_slides', 'excel', 'word', 'powerpoint')
    ),
    link TEXT NOT NULL,
    placed_at REAL NOT NULL
);
CREATE TABLE atlas_folders (
    provider TEXT NOT NULL,
    account TEXT NOT NULL,
    folder_id TEXT NOT NULL,
    PRIMARY KEY (provider, account)
);
