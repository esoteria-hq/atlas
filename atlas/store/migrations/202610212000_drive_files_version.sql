-- What a Drive file was when Atlas last wrote it, as its drive marks each change (Google's
-- modifiedTime, OneDrive's cTag), so a new version within the same work never writes over an edit
-- the rep made since (docs/adr/2026-10-21-office-files-live-in-the-reps-drive.md).
ALTER TABLE drive_files ADD COLUMN version TEXT NOT NULL DEFAULT '';
