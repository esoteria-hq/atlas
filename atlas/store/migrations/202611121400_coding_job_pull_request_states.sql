-- A coding job's pull request's state as GitHub last told it (`pr_state`: draft, open, merged or
-- closed; null until GitHub says it moved, the request then as it opened: a draft or open), for
-- the job's card.
ALTER TABLE coding_job_repositories ADD COLUMN pr_state TEXT;
