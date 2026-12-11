CREATE TABLE canvas_live_consents (
    canvas_id TEXT PRIMARY KEY REFERENCES canvases(id) ON DELETE CASCADE,
    sources_digest TEXT NOT NULL,
    approved_at REAL NOT NULL
);
