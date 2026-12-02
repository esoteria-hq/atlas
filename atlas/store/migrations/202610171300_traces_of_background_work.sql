-- Background work in Traces: a model call a job makes outside any run is recorded under that job's
-- run; a Subagent's run names the run that assigned it; a routine's run names its routine and the
-- occurrence it did.
ALTER TABLE trace_calls ADD COLUMN job_run_id INTEGER;
CREATE INDEX trace_calls_by_job_run ON trace_calls(job_run_id) WHERE job_run_id IS NOT NULL;
ALTER TABLE runs ADD COLUMN parent_run_id TEXT;
ALTER TABLE runs ADD COLUMN routine_id TEXT;
ALTER TABLE runs ADD COLUMN occurrence TEXT;
