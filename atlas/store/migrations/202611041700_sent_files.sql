-- Each file Atlas made that a chat sent the user (SendToUser attached it), so What Atlas did lists
-- the finished file and not the working copies made on the way to it (issue 76;
-- `published_files.sent`). Gone with its file.
CREATE TABLE sent_files (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    sent_at REAL NOT NULL
);
