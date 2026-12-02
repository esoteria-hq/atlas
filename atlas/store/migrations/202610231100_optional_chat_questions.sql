-- Optional chat questions survive a run without pausing its independent work.
CREATE TABLE chat_questions (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    call_id TEXT NOT NULL,
    direction_id INTEGER NOT NULL,
    arguments TEXT NOT NULL,
    answered INTEGER NOT NULL DEFAULT 0 CHECK(answered IN (0,1))
);
