CREATE TABLE meeting_visuals (
    recording_id TEXT NOT NULL REFERENCES recordings(id) ON DELETE CASCADE,
    tag TEXT NOT NULL,
    at_sec REAL NOT NULL CHECK (at_sec >= 0),
    caption TEXT NOT NULL DEFAULT '',
    media_type TEXT NOT NULL CHECK (media_type IN ('image/png', 'image/jpeg', 'image/webp')),
    sha256 TEXT NOT NULL,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    kept INTEGER NOT NULL DEFAULT 0 CHECK (kept IN (0, 1)),
    created_at REAL NOT NULL,
    PRIMARY KEY (recording_id, tag)
);

CREATE INDEX meeting_visuals_by_recording
    ON meeting_visuals (recording_id, kept, at_sec, tag);
