-- Which revision of each Notepad page a task last read whole or wrote, so write_file never
-- replaces a page another task changed since (Hermes's stale-write rule,
-- docs/adr/2026-10-14-the-notepad-lives-on-the-server.md). Deleted with the task.
CREATE TABLE notepad_reads (
    task_id TEXT NOT NULL REFERENCES tasks (id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    revision INTEGER NOT NULL,
    PRIMARY KEY (task_id, name)
);
