-- The structured content a file Atlas made was built from, kept beside it, so an edit changes the
-- source and rebuilds the file (.scratch/files-and-documents/issues/12).
CREATE TABLE document_sources (
    file_id TEXT PRIMARY KEY REFERENCES published_files(id) ON DELETE CASCADE,
    spec_json TEXT NOT NULL
);
