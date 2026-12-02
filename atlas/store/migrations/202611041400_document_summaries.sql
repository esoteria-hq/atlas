-- The one line Atlas wrote on what a file says when it saved it, shown under the file's title on
-- its Documents card (.scratch/home-today-output/issues/04). Beside the file, not a column of it:
-- the release before inserts and reads published_files by position.
CREATE TABLE document_summaries (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    summary TEXT NOT NULL
);
