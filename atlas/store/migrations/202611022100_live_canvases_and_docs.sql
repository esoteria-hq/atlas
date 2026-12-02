-- Live Canvases (.scratch/live-pages): each source's last value, kept by Canvas and source id
-- across versions; each picture a Canvas holds; and Docs, the Markdown documents the user and
-- Atlas both edit, every save a version.
CREATE TABLE canvas_source_values (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL,
    value TEXT NOT NULL,
    as_of REAL NOT NULL,
    error TEXT,
    -- The source's declaration the value was kept for (`canvas_sources.declaration`); a new
    -- version that changes it draws its snapshot until the source is read or set again.
    declared TEXT NOT NULL,
    PRIMARY KEY (canvas_id, source_id)
);
CREATE TABLE canvas_refreshes (
    canvas_id TEXT PRIMARY KEY REFERENCES canvases(id) ON DELETE CASCADE,
    at REAL NOT NULL
);
CREATE TABLE canvas_images (
    canvas_id TEXT NOT NULL REFERENCES canvases(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    media_type TEXT NOT NULL,
    content BLOB NOT NULL,
    digest TEXT NOT NULL,
    created_at REAL NOT NULL,
    PRIMARY KEY (canvas_id, name)
);
CREATE TABLE docs (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE doc_versions (
    doc_id TEXT NOT NULL REFERENCES docs(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    body TEXT NOT NULL,
    by TEXT NOT NULL CHECK (by IN ('atlas', 'user')),
    file_id TEXT,
    created_at REAL NOT NULL,
    PRIMARY KEY (doc_id, version)
);
-- A card's file finds its Doc (`docs.of_file`) on every look the open Doc pane takes.
CREATE INDEX doc_versions_file ON doc_versions(file_id) WHERE file_id IS NOT NULL;
