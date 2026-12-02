-- An in-flight export may finish after its receipt was removed by session deletion.
-- Never reuse that identity: its late acknowledgment must not erase or delay the new deletion.
ALTER TABLE trace_outbox RENAME TO trace_outbox_before_identities;
CREATE TABLE trace_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    what TEXT NOT NULL CHECK (what IN ('run', 'job', 'delete', 'expire', 'score')),
    run_id TEXT,
    job_run_id INTEGER,
    trace_ids TEXT,
    mark TEXT,
    queued_at REAL NOT NULL,
    next_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT
);
INSERT INTO trace_outbox
    (id, what, run_id, job_run_id, trace_ids, mark, queued_at, next_at, attempts, last_error)
SELECT id, what, run_id, job_run_id, trace_ids, mark, queued_at, next_at, attempts, last_error
FROM trace_outbox_before_identities;
DROP TABLE trace_outbox_before_identities;
CREATE UNIQUE INDEX trace_outbox_once_per_run ON trace_outbox(run_id) WHERE what = 'run';
CREATE UNIQUE INDEX trace_outbox_once_per_job_run ON trace_outbox(job_run_id) WHERE what = 'job';
CREATE INDEX trace_outbox_due ON trace_outbox(next_at, id);
