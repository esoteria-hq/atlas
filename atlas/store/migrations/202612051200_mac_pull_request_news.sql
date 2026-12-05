-- GitHub's news of a coding job's pull request on the user's Mac that no webhook brings (a
-- Repository the user didn't pick), read with the user's own gh on the Mac
-- (atlas/api/mac_pull_requests.py) and kept as a receipt like a webhook's: it comes through no
-- GitHub connection, and gh names no Repository by GitHub's number, so both may be NULL now.
-- SQLite drops a NOT NULL only by rebuilding the table; every column, row and index is kept.
CREATE TABLE github_event_receipts_rebuilt (
    id TEXT PRIMARY KEY,
    connection_id TEXT REFERENCES connections(id) ON DELETE CASCADE,
    delivery_id TEXT NOT NULL UNIQUE,
    event TEXT NOT NULL,
    action TEXT NOT NULL DEFAULT '',
    repository_id INTEGER,
    full_name TEXT NOT NULL,
    pull_request INTEGER,
    head_sha TEXT,
    payload TEXT NOT NULL,
    received_at REAL NOT NULL,
    job_id TEXT,
    news TEXT,
    tell_task_id TEXT,
    told INTEGER NOT NULL DEFAULT 0,
    routines_at REAL,
    set_aside TEXT
);
INSERT INTO github_event_receipts_rebuilt
    (id, connection_id, delivery_id, event, action, repository_id, full_name, pull_request,
     head_sha, payload, received_at, job_id, news, tell_task_id, told, routines_at, set_aside)
SELECT id, connection_id, delivery_id, event, action, repository_id, full_name, pull_request,
    head_sha, payload, received_at, job_id, news, tell_task_id, told, routines_at, set_aside
FROM github_event_receipts;
DROP TABLE github_event_receipts;
ALTER TABLE github_event_receipts_rebuilt RENAME TO github_event_receipts;
CREATE INDEX github_event_receipts_untold ON github_event_receipts(told, job_id)
    WHERE news IS NOT NULL;
CREATE INDEX github_event_receipts_by_pull_request
    ON github_event_receipts(repository_id, pull_request);
CREATE INDEX github_event_receipts_for_routines ON github_event_receipts(received_at)
    WHERE routines_at IS NULL;

-- Each such pull request's reads: the one asked about (`pr_url`, the job's end's; another is read
-- afresh), when the Mac was last asked, when it first answered (NULL until then: that first read
-- is what was already there, told to nobody), how GitHub last said it stands (open, draft, merged,
-- closed; a merged or closed one is asked no more), and whether the Mac no longer has the job.
CREATE TABLE mac_pull_request_reads (
    job_id TEXT PRIMARY KEY REFERENCES coding_jobs(job_id) ON DELETE CASCADE,
    pr_url TEXT NOT NULL,
    asked_at REAL NOT NULL,
    read_at REAL,
    pr_state TEXT,
    gone INTEGER NOT NULL DEFAULT 0
);

-- When the engine kept a coding job's last end (NULL for one kept before this, or still working):
-- a first read of a Mac job's pull request takes what is dated before it as already seen.
ALTER TABLE coding_jobs ADD COLUMN ended_at REAL;
