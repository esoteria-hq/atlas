-- A coding job's pull request's state as GitHub last told it (`pr_state`: draft, open, merged or
-- closed; null until GitHub says it moved, the request then as it opened: a draft or open), for
-- the job's card, as Grok Bot's cloud agent card shows its pull request's state
-- (.scratch/coding-agents/issues/22-the-coding-job-card-at-grok-bot-s-level.md).
ALTER TABLE coding_job_repositories ADD COLUMN pr_state TEXT;
