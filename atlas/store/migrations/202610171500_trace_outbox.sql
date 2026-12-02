-- What waits to reach Esoteria's Langfuse (the worker's copy, `proactive/trace_copy.py`): a
-- finished run's Trace, a job run's model calls, a run's mark as a score, traces to delete there
-- because the rep deleted them (their test items too), or copies to delete for their age (test
-- items kept). Oldest first; a failure waits longer each time.
CREATE TABLE trace_outbox (
    id INTEGER PRIMARY KEY,
    what TEXT NOT NULL CHECK (what IN ('run', 'job', 'delete', 'expire', 'score')),
    run_id TEXT,
    job_run_id INTEGER,
    -- For a deletion or an expiry: the JSON array of Langfuse trace ids.
    trace_ids TEXT,
    -- For a score: the name of the run's mark it sends as it is then (`run_marks`).
    mark TEXT,
    queued_at REAL NOT NULL,
    next_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
CREATE UNIQUE INDEX trace_outbox_once_per_run ON trace_outbox(run_id) WHERE what = 'run';
CREATE UNIQUE INDEX trace_outbox_once_per_job_run ON trace_outbox(job_run_id) WHERE what = 'job';
CREATE INDEX trace_outbox_due ON trace_outbox(next_at, id);


-- Each trace sent to Langfuse, so its copy there can be deleted 90 days after what it holds
-- happened (`sent_at`: the run's start, or the job run's).
CREATE TABLE trace_copies (
    trace_id TEXT PRIMARY KEY,
    sent_at REAL NOT NULL
);
CREATE INDEX trace_copies_by_age ON trace_copies(sent_at);
