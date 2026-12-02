-- A model call made outside any run or job (a side call) is copied to Langfuse too
-- (.scratch/langfuse-live/issues/12-side-calls-reach-langfuse.md). A coding job's calls through
-- the model relay name their coding job, so they go as one trace; each side call notes when
-- Langfuse took its copy (-1: never to be copied), so no span is ever sent twice.
ALTER TABLE trace_calls ADD COLUMN coding_job_id TEXT;
ALTER TABLE trace_calls ADD COLUMN copied_at REAL;
-- The worker's sweep reads the oldest side calls never copied. Its three null columns lead, so
-- SQLite picks this index over `trace_calls_by_run` (which would scan every run-less call and sort
-- them) and reads them in order of `started_at` with no sort.
CREATE INDEX trace_calls_side_uncopied ON trace_calls(run_id, job_run_id, copied_at, started_at)
    WHERE run_id IS NULL AND job_run_id IS NULL AND copied_at IS NULL;
CREATE INDEX trace_calls_by_coding_job ON trace_calls(coding_job_id)
    WHERE coding_job_id IS NOT NULL;
-- No backfill: the side calls made before this release are never copied, so an upgrade sends none
-- of them (old coding jobs' calls among them, which name no coding job) ahead of new runs' Traces.
UPDATE trace_calls SET copied_at = -1 WHERE run_id IS NULL AND job_run_id IS NULL;

-- A card's press recorded in its run's Trace (`traces.card_pressed`, call id `card:…`) goes to
-- Langfuse alone, once, after its run's own copy: `copied_at` is when Langfuse took it (-1: an Admin
-- gave it up). No card press was recorded before this release, so none needs marking here.
ALTER TABLE trace_tool_calls ADD COLUMN copied_at REAL;
CREATE INDEX trace_tool_calls_presses_uncopied ON trace_tool_calls(run_id)
    WHERE copied_at IS NULL AND call_id LIKE 'card:%';

-- A copy sent whose answer was lost (Langfuse may or may not have taken it): never sent again, and
-- counted as possibly missing from Langfuse while the copy is kept.
ALTER TABLE trace_copies ADD COLUMN uncertain_at REAL;

-- The outbox takes a coding job's calls ('coding_job'), a lone side call ('side'), and a card's
-- press in a run already copied ('tool': alone into the run's trace, since Langfuse files a span
-- sent again twice; .scratch/langfuse-live/issues/19-a-card-press-is-in-its-runs-trace.md). SQLite
-- changes a CHECK only by a rebuild, which keeps every column and every row's id, and carries
-- the id sequence over so an id once used is never handed out again
-- (202610172230_keep_trace_outbox_identities.sql).
ALTER TABLE trace_outbox RENAME TO trace_outbox_before_side_calls;
CREATE TABLE trace_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    what TEXT NOT NULL
        CHECK (what IN ('run', 'job', 'delete', 'expire', 'score', 'coding_job', 'side', 'tool')),
    run_id TEXT,
    job_run_id INTEGER,
    trace_ids TEXT,
    mark TEXT,
    queued_at REAL NOT NULL,
    next_at REAL NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    refused_at REAL,
    -- A 'coding_job' item's coding job; a 'side' item's model call or a 'tool' item's tool call.
    coding_job_id TEXT,
    call_id TEXT,
    -- A refused 'coding_job' item: the calls (JSON ids) its refused export carried, which an
    -- Admin's discard gives up on, and no call of the job made after.
    refused_calls TEXT
);
INSERT INTO trace_outbox
    (id, what, run_id, job_run_id, trace_ids, mark, queued_at, next_at, attempts, last_error,
     refused_at)
SELECT id, what, run_id, job_run_id, trace_ids, mark, queued_at, next_at, attempts, last_error,
       refused_at
FROM trace_outbox_before_side_calls;
DELETE FROM sqlite_sequence WHERE name = 'trace_outbox';
INSERT INTO sqlite_sequence (name, seq)
SELECT 'trace_outbox', seq FROM sqlite_sequence WHERE name = 'trace_outbox_before_side_calls';
DROP TABLE trace_outbox_before_side_calls;
CREATE UNIQUE INDEX trace_outbox_once_per_run ON trace_outbox(run_id) WHERE what = 'run';
CREATE UNIQUE INDEX trace_outbox_once_per_job_run ON trace_outbox(job_run_id) WHERE what = 'job';
CREATE UNIQUE INDEX trace_outbox_once_per_coding_job ON trace_outbox(coding_job_id)
    WHERE what = 'coding_job';
CREATE UNIQUE INDEX trace_outbox_once_per_side_call ON trace_outbox(call_id) WHERE what = 'side';
CREATE UNIQUE INDEX trace_outbox_once_per_tool_call ON trace_outbox(run_id, call_id)
    WHERE what = 'tool';
CREATE INDEX trace_outbox_due ON trace_outbox(next_at, id);
