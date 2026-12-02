-- What a coding job's card shows (atlas/api/coding_job_cards.py): the launch step it sits under,
-- and how the job stands as last read (starting, working, or how it ended; stopped once the user
-- stopped its task). Jobs launched before this keep their end, and a job still working reads its
-- state on the next pass.
ALTER TABLE coding_jobs ADD COLUMN tool_call_id TEXT NOT NULL DEFAULT '';
ALTER TABLE coding_jobs ADD COLUMN state TEXT NOT NULL DEFAULT 'starting';
UPDATE coding_jobs SET state = json_extract(outcome, '$.state') WHERE outcome IS NOT NULL;
UPDATE coding_jobs SET state = 'stopped' WHERE outcome IS NULL AND dropped = 1;
