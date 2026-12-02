-- Shares of a file Atlas made (.scratch/files-and-documents/issues/20) and, with canvas_id, of a
-- Canvas (21): with named people (`people`, their emails), whom the website's sign-in proves, or
-- as a link anyone holding it opens until it ends. The link's last part is `token`, kept so the
-- user can copy it again; a revoked share stays for the record and opens nothing.
CREATE TABLE file_shares (
    id TEXT PRIMARY KEY,
    file_id TEXT REFERENCES published_files(id) ON DELETE CASCADE,
    canvas_id TEXT REFERENCES canvases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('people', 'link')),
    people TEXT NOT NULL DEFAULT '[]',
    token TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL,
    expires_at REAL,
    revoked_at REAL,
    CHECK ((file_id IS NULL) <> (canvas_id IS NULL)),
    CHECK (kind = 'people' OR expires_at IS NOT NULL)
);
CREATE INDEX file_shares_of_file ON file_shares(file_id);
CREATE INDEX file_shares_of_canvas ON file_shares(canvas_id);
