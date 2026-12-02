-- Jobs: the work the worker runs on a schedule, one row each, and every run of them. Built-in jobs
-- are rows added here, so a deploy's migration gives every profile a new one
-- (docs/adr/2026-10-09-jobs-are-rows-not-timers.md). Times are Unix seconds (REAL).

CREATE TABLE jobs (
    -- A built-in job's id is its kind, so a migration can name it.
    id TEXT PRIMARY KEY,
    -- What the job runs, such as 'rolodex.read'. A worker leaves alone a kind it doesn't know (a
    -- release rolled back to, older than the migration that added the job).
    kind TEXT NOT NULL,
    every_seconds REAL NOT NULL CHECK (every_seconds > 0),
    -- Moved on when a worker claims the job, before it runs, so a run is never repeated.
    next_run_at REAL NOT NULL,
    -- Until when a worker holds the job; NULL while none does.
    lease_until REAL,
    -- How its last run ended; NULL until it has run.
    last_status TEXT CHECK (last_status IN ('ok', 'failed', 'cut_off')),
    -- Failed or cut-off runs in a row; each one waits longer before the next try.
    failure_streak INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);

CREATE TABLE job_runs (
    id INTEGER PRIMARY KEY,
    job_id TEXT NOT NULL REFERENCES jobs (id) ON DELETE CASCADE,
    started_at REAL NOT NULL,
    finished_at REAL,
    status TEXT NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'ok', 'failed', 'cut_off')),
    -- What the run did, in counts: a JSON object such as {"people": 12}.
    summary TEXT NOT NULL DEFAULT '{}',
    error TEXT
);

CREATE INDEX job_runs_by_job ON job_runs (job_id, started_at);

-- Reading the rep's mail, calendar and CRM into the Rolodex, every 15 minutes, from the first look.
INSERT INTO jobs (id, kind, every_seconds, next_run_at) VALUES ('rolodex.read', 'rolodex.read', 900, 0);
