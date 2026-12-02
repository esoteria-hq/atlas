-- The hourly memory upkeep and the weekly skill review are jobs the engine (`atlas serve`) runs, each
-- on a worker of its own (atlas/api/own_work.py), recorded in job_runs like every job
-- (.scratch/upkeep-job-rows/spec.md). Their own tables, memory_upkeep_checks and
-- skill_review_checks, are no longer read or written; the release before still reads them, so they
-- are dropped in a later release. A profile's last check carries over: recorded as the job's first
-- run, and its next run one every after it. A profile that never checked, or whose check a crashed
-- Forget everything left held (checked_at inf), runs the job at the first look.

INSERT INTO jobs (id, kind, every_seconds, next_run_at, last_status)
SELECT 'memory.upkeep', 'memory.upkeep', 3600, COALESCE(MAX(checked_at) + 3600, 0),
    CASE WHEN COUNT(checked_at) > 0 THEN 'ok' END
FROM memory_upkeep_checks WHERE checked_at < 253402300799;

INSERT INTO job_runs (job_id, started_at, finished_at, status)
SELECT 'memory.upkeep', checked_at, checked_at, 'ok'
FROM memory_upkeep_checks WHERE checked_at < 253402300799;

INSERT INTO jobs (id, kind, every_seconds, next_run_at, last_status)
SELECT 'skill.review', 'skill.review', 604800, COALESCE(MAX(checked_at) + 604800, 0),
    CASE WHEN COUNT(checked_at) > 0 THEN 'ok' END
FROM skill_review_checks WHERE checked_at < 253402300799;

INSERT INTO job_runs (job_id, started_at, finished_at, status)
SELECT 'skill.review', checked_at, checked_at, 'ok'
FROM skill_review_checks WHERE checked_at < 253402300799;
