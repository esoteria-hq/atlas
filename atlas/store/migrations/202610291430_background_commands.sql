-- The background commands a task started on its cloud computer, followed until the run has been
-- told how each ended and the line its watch matched (atlas/store/background_commands.py).
CREATE TABLE background_commands (
    command_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    command TEXT NOT NULL,
    watch TEXT,
    -- Past this, a command still unread is taken as ended with an unknown outcome.
    give_up_at REAL NOT NULL,
    watched TEXT,
    watched_told INTEGER NOT NULL DEFAULT 0,
    -- The saved receipt it ended with (JSON), once read.
    outcome TEXT,
    outcome_told INTEGER NOT NULL DEFAULT 0,
    -- The user's Stop: nothing more is read or told.
    dropped INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL
);
CREATE INDEX background_commands_by_task ON background_commands(task_id);
