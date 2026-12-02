-- The task a coding job's place knows it by (`runs_as`): the task that launched it, or the later
-- task that took it over with a follow-up. It stays when the job's end is handed to a later turn
-- of its chat (`task_id`, the task told), so that turn's follow-ups, dump and the work view still
-- name the task the cloud computer holds the job for. NULL, for a job kept before, is `task_id`.
ALTER TABLE coding_jobs ADD COLUMN runs_as TEXT;
