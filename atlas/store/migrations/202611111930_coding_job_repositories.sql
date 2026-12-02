-- The Repository each coding job works in (atlas/store/coding_job_repositories.py): the GitHub
-- connection and the picked Repository it came from, the branch and commit it was checked out at,
-- whether its pull request opens as a draft, and what the server has pushed and opened for it.
CREATE TABLE coding_job_repositories (
    job_id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    connection_id TEXT NOT NULL,
    repository_id INTEGER NOT NULL,
    full_name TEXT NOT NULL,
    base_branch TEXT NOT NULL,
    base_commit TEXT,
    draft INTEGER NOT NULL DEFAULT 0,
    -- The Work branch's commit on GitHub as the server last pushed it.
    pushed TEXT,
    pr_number INTEGER,
    pr_url TEXT,
    made_at REAL NOT NULL
);
CREATE INDEX coding_job_repositories_by_task ON coding_job_repositories(task_id);
