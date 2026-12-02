-- Canvases (.scratch/files-and-documents/issues/16): each one's versions that compiled, newest
-- shown, each the source Atlas wrote, the module the compiler made of it and the published file
-- the chat's card shows; and the draft a write or edit that failed to compile left, which the
-- next edit patches while the last version that compiled keeps showing.
CREATE TABLE canvases (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL,
    draft TEXT,
    draft_errors TEXT
);
CREATE TABLE canvas_versions (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    source TEXT NOT NULL,
    module TEXT NOT NULL,
    file_id TEXT NOT NULL UNIQUE REFERENCES published_files(id) ON DELETE CASCADE,
    created_at REAL NOT NULL,
    PRIMARY KEY (canvas_id, version)
);
