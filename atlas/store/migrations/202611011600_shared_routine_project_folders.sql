-- Routines with the same sole Project share its moved folder at the home's top. Generated
-- routines/<name> folders still have one owner; every column and existing assignment stays.
CREATE TABLE routine_folders_shared (
    folder TEXT NOT NULL COLLATE NOCASE,
    routine_id TEXT NOT NULL PRIMARY KEY,
    named_at REAL NOT NULL
);
INSERT INTO routine_folders_shared (folder, routine_id, named_at)
SELECT folder, routine_id, named_at FROM routine_folders;
DROP TABLE routine_folders;
ALTER TABLE routine_folders_shared RENAME TO routine_folders;
CREATE UNIQUE INDEX routine_folders_generated ON routine_folders (folder)
WHERE instr(folder, '/') > 0;
