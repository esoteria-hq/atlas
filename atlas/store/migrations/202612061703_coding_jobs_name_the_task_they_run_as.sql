-- A coding job kept before it named the task it runs as runs as the task that launched it.
UPDATE coding_jobs SET runs_as = task_id WHERE runs_as IS NULL;
