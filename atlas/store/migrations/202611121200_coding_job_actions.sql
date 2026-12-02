-- What CodingAgent keeps of a coding job beyond its launch, Grok Bot's CloudAgent's way
-- (.scratch/coding-agents/issues/20-the-coding-agent-tool-does-what-grok-bot-s-does.md): when it
-- was archived (`archived_at`, kept from lists until unarchived) or deleted (`deleted_at`, kept
-- for the Trail, gone from every list), its change counts as last read while it works
-- (`changes`, JSON added/removed/files), the model the user asked for (`model`), the names of the
-- user's secrets set for each of its runs (`secret_names`, JSON, never values), how many runs it
-- has had (`runs`), who started the latest one (`run_by`: the chat, a routine's run, a Wake-up or
-- the Coordinator, as the session's source names it) and how many runs in a row nobody watched
-- (`unattended_runs`). And each chat that watches a job it didn't launch: once (the run going on
-- when it began watching, `adopted` 0) or every later run (`adopted` 1), told of each run's end up
-- to `told_runs`. And when a job's pull request first opened (`opened_at`), for Home's Today's
-- output, where a pull request opened with no card is a Result.
ALTER TABLE coding_jobs ADD COLUMN archived_at REAL;
ALTER TABLE coding_jobs ADD COLUMN deleted_at REAL;
ALTER TABLE coding_jobs ADD COLUMN changes TEXT;
ALTER TABLE coding_jobs ADD COLUMN model TEXT;
ALTER TABLE coding_jobs ADD COLUMN secret_names TEXT;
ALTER TABLE coding_jobs ADD COLUMN runs INTEGER NOT NULL DEFAULT 1;
ALTER TABLE coding_jobs ADD COLUMN run_by TEXT;
ALTER TABLE coding_jobs ADD COLUMN unattended_runs INTEGER NOT NULL DEFAULT 0;
ALTER TABLE coding_job_repositories ADD COLUMN opened_at REAL;

CREATE TABLE coding_job_watches (
    job_id TEXT NOT NULL REFERENCES coding_jobs(job_id) ON DELETE CASCADE,
    session_id TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    adopted INTEGER NOT NULL DEFAULT 0,
    told_runs INTEGER NOT NULL DEFAULT 0,
    since REAL NOT NULL,
    PRIMARY KEY (job_id, session_id)
);
