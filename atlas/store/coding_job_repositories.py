"""The Repository each coding job works in: the GitHub connection and picked Repository it was
checked out from, the branch and commit it started at, whether its pull request opens as a draft,
and what the server has pushed to its Work branch and the pull request it opened. A job working in
a folder of its own (a greenfield job's new repository) has none. Kept until its task is deleted;
no tokens."""

import sqlite3
from dataclasses import dataclass, replace

from atlas.store.db import transaction


@dataclass(frozen=True)
class JobRepository:
    job_id: str
    task_id: str
    connection_id: str
    repository_id: int
    full_name: str
    base_branch: str
    # None for a Repository with no commits yet.
    base_commit: str | None
    draft: bool
    made_at: float
    pushed: str | None = None
    pr_number: int | None = None
    pr_url: str | None = None
    # Its pull request's state as GitHub last told it (draft, open, merged, closed); None until
    # GitHub says it moved.
    pr_state: str | None = None


def keep(database: sqlite3.Connection, repository: JobRepository) -> None:
    """Keep where the job was checked out from; a job checked out again keeps its first."""
    with transaction(database):
        database.execute(
            "INSERT INTO coding_job_repositories(job_id,task_id,connection_id,repository_id,"
            "full_name,base_branch,base_commit,draft,made_at) VALUES(?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(job_id) DO NOTHING",
            (
                repository.job_id,
                repository.task_id,
                repository.connection_id,
                repository.repository_id,
                repository.full_name,
                repository.base_branch,
                repository.base_commit,
                int(repository.draft),
                repository.made_at,
            ),
        )


def find(database: sqlite3.Connection, job_id: str) -> JobRepository | None:
    row = database.execute(
        "SELECT job_id,task_id,connection_id,repository_id,full_name,base_branch,base_commit,"
        "draft,made_at,pushed,pr_number,pr_url,pr_state FROM coding_job_repositories "
        "WHERE job_id=?",
        (job_id,),
    ).fetchone()
    if row is None:
        return None
    job_id, task_id, connection_id, repository_id, full_name, branch, commit = row[:7]
    draft, made_at, pushed, number, url, state = row[7:]
    return JobRepository(
        job_id,
        task_id,
        connection_id,
        repository_id,
        full_name,
        branch,
        commit,
        bool(draft),
        made_at,
        pushed,
        number,
        url,
        state,
    )


def with_pull_request(
    database: sqlite3.Connection, connection_id: str, repository_id: int, number: int
) -> str | None:
    """The coding job whose pull request is `number` in the Repository, reached through
    `connection_id`; None for a pull request no coding job opened."""
    row = database.execute(
        "SELECT job_id FROM coding_job_repositories WHERE connection_id=? AND repository_id=? "
        "AND pr_number=? ORDER BY made_at DESC LIMIT 1",
        (connection_id, repository_id, number),
    ).fetchone()
    return row[0] if row else None


def taken_over(database: sqlite3.Connection, job_id: str, task_id: str) -> None:
    """The job is `task_id`'s now (a later task of its chat followed it up), and its Repository
    goes with that task. In the caller's transaction."""
    database.execute(
        "UPDATE coding_job_repositories SET task_id=? WHERE job_id=?", (task_id, job_id)
    )


def pushed(database: sqlite3.Connection, job: JobRepository, tip: str) -> JobRepository:
    """GitHub took the Work branch at `tip`."""
    with transaction(database):
        database.execute(
            "UPDATE coding_job_repositories SET pushed=? WHERE job_id=?", (tip, job.job_id)
        )
    return replace(job, pushed=tip)


def opened(
    database: sqlite3.Connection, job: JobRepository, number: int, url: str, *, now: float
) -> JobRepository:
    """The job's pull request is `number`, at `url`, opened first at `now` (an update keeps when
    it first opened)."""
    with transaction(database):
        database.execute(
            "UPDATE coding_job_repositories SET pr_number=?, pr_url=?,"
            " opened_at=COALESCE(opened_at,?) WHERE job_id=?",
            (number, url, now, job.job_id),
        )
    return replace(job, pr_number=number, pr_url=url)


def pull_request_moved(database: sqlite3.Connection, job_id: str, state: str) -> None:
    """GitHub says the job's pull request is now `state`: draft, open, merged or closed."""
    with transaction(database):
        database.execute(
            "UPDATE coding_job_repositories SET pr_state=? WHERE job_id=?", (state, job_id)
        )
