-- The transcript of an audio message file (atlas.store.message_files), made the first time Atlas
-- reads the file and kept with it: deleted with the file, and so with its session.
CREATE TABLE message_file_transcripts (
    file_id TEXT PRIMARY KEY REFERENCES message_files(id) ON DELETE CASCADE,
    text TEXT NOT NULL,
    seconds REAL NOT NULL,
    speakers INTEGER NOT NULL,
    created_at REAL NOT NULL
);
