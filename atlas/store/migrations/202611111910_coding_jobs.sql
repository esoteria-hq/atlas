-- The coding jobs a task launched (atlas/store/coding_jobs.py), followed until the run that
-- launched each has been told how it ended, as background commands are: which coding agent does
-- it and where, the repository it works in, its title and Work branch, and its receipt once read.
CREATE TABLE coding_jobs (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    agent TEXT NOT NULL,
    place TEXT NOT NULL,
    repo TEXT NOT NULL,
    title TEXT NOT NULL,
    work_branch TEXT,
    -- Past this, a job still unread is taken as ended with an unknown outcome.
    give_up_at REAL NOT NULL,
    -- The receipt it ended with (JSON), once read.
    outcome TEXT,
    outcome_told INTEGER NOT NULL DEFAULT 0,
    -- The user's Stop: nothing more is read or told.
    dropped INTEGER NOT NULL DEFAULT 0,
    started_at REAL NOT NULL
);
CREATE INDEX coding_jobs_by_task ON coding_jobs(task_id);
CREATE INDEX coding_jobs_unended ON coding_jobs(started_at) WHERE dropped = 0 AND outcome IS NULL;
