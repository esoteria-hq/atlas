-- Each chat's task folder in the cloud computer's home folder (`chats/<name>`), named the first
-- time the chat uses the cloud computer and never changed, so a rename doesn't move its files.
-- Not deleted with its session: the folder's files outlive the chat, so its name stays taken
-- (docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md).
CREATE TABLE task_folders (
    folder TEXT PRIMARY KEY COLLATE NOCASE,
    session_id TEXT NOT NULL UNIQUE,
    named_at REAL NOT NULL
);
