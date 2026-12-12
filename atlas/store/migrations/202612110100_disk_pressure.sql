-- Cloud computer low-disk episodes already reminded in a speaking chat run.
-- Each episode_id is recorded once so the model warns the user once per episode.

CREATE TABLE disk_pressure_reminders (
    episode_id TEXT PRIMARY KEY,
    pressure TEXT NOT NULL,
    reminded_at REAL NOT NULL
);
