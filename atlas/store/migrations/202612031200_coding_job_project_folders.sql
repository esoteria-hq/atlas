-- The Project folder a coding job on the user's Mac works in a side copy of (a git worktree), by
-- its path from the home folder (`~/code/billing`); NULL for a job in a Repository or a new
-- project. Such a job's `repo` holds the project's name, as the user calls it.
ALTER TABLE coding_jobs ADD COLUMN folder TEXT;
