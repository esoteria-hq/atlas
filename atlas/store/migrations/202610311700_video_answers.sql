-- What the watchVideo Subagent answered about a video the user sent in chat, kept with the file
-- and gone with it (.scratch/files-and-documents/issues/08-video-in-chat.md).
CREATE TABLE video_answers (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    file_id TEXT NOT NULL REFERENCES message_files(id) ON DELETE CASCADE,
    question TEXT NOT NULL,
    answer TEXT,
    asked_at REAL NOT NULL
);
CREATE INDEX video_answers_by_file ON video_answers(file_id, asked_at);
