"""The reads of a coding job's pull request through the user's Mac (`api.mac_pull_requests`), for a
pull request no webhook brings news of: the pull request a job's end named that the server checked
(`coding_jobs.pr_checked`) and kept no Repository for (a Repository the user didn't pick). Each
keeps when its Mac was last asked, whether it ever answered for that pull request (its first answer
is what was already there), how GitHub last said it stands, and whether the Mac no longer has the
job. No tokens."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction

# How a pull request stands once nothing more happens on it that the job's run follows up.
_SETTLED = ("merged", "closed")
_URL = "json_extract(j.outcome,'$.pr_url')"


@dataclass(frozen=True)
class Due:
    """A pull request to read now: its job, the pull request's address, and when the engine kept
    the job's last end (None for an end kept before that was recorded)."""

    job_id: str
    url: str
    ended_at: float | None


def due(
    database: sqlite3.Connection, *, now: float, every: float, require_route: bool = True
) -> list[Due]:
    """The pull requests to read now, oldest job first: of each job on a Mac not dropped or deleted
    whose end named a pull request the server checked and tied to no routed GitHub Repository, one
    never asked about, or asked `every` seconds ago or more while it stays open and the Mac has the
    job."""
    route_join = (
        "JOIN github_event_routes g ON g.connection_id=c.connection_id " if require_route else ""
    )
    rows = database.execute(
        f"SELECT j.job_id,{_URL},j.ended_at FROM coding_jobs j "
        "LEFT JOIN mac_pull_request_reads r ON r.job_id=j.job_id "
        f"WHERE j.place='mac' AND j.dropped=0 AND j.deleted_at IS NULL AND {_URL} IS NOT NULL "
        f"AND j.pr_checked={_URL} AND NOT EXISTS (SELECT 1 FROM coding_job_repositories c "
        f"{route_join}"
        "WHERE c.job_id=j.job_id AND c.pr_number IS NOT NULL) "
        f"AND (r.job_id IS NULL OR r.pr_url<>{_URL} OR (r.gone=0 "
        "AND COALESCE(r.pr_state,'open') NOT IN (?,?) AND r.asked_at<=?)) ORDER BY j.started_at",
        (*_SETTLED, now - every),
    ).fetchall()
    return [Due(job_id, url, ended_at) for job_id, url, ended_at in rows]


def asked(database: sqlite3.Connection, job_id: str, url: str, *, now: float) -> bool:
    """The Mac is asked about the job's pull request at `url` now; another pull request than the
    one last asked about is read afresh. Whether it has never answered for this one, so its answer
    is what was already there."""
    with transaction(database):
        database.execute(
            "INSERT INTO mac_pull_request_reads(job_id,pr_url,asked_at) VALUES(?,?,?) "
            "ON CONFLICT(job_id) DO UPDATE SET asked_at=excluded.asked_at,"
            " read_at=CASE WHEN pr_url=excluded.pr_url THEN read_at END,"
            " pr_state=CASE WHEN pr_url=excluded.pr_url THEN pr_state END,"
            " gone=CASE WHEN pr_url=excluded.pr_url THEN gone ELSE 0 END,"
            " pr_url=excluded.pr_url",
            (job_id, url, now),
        )
        row = database.execute(
            "SELECT read_at FROM mac_pull_request_reads WHERE job_id=?", (job_id,)
        ).fetchone()
    return row[0] is None


def read(database: sqlite3.Connection, job_id: str, state: str, *, now: float) -> bool:
    """The Mac read the job's pull request, which stands `state` (open, draft, merged, closed).
    Whether that changed how it stood. In the caller's transaction."""
    was = state_of(database, job_id)
    database.execute(
        "UPDATE mac_pull_request_reads SET read_at=?, pr_state=? WHERE job_id=?",
        (now, state, job_id),
    )
    return was != state


def gone(database: sqlite3.Connection, job_id: str) -> None:
    """The Mac has no such job, or no pull request of it: it is asked no more."""
    with transaction(database):
        database.execute("UPDATE mac_pull_request_reads SET gone=1 WHERE job_id=?", (job_id,))


def state_of(database: sqlite3.Connection, job_id: str) -> str | None:
    """How the job's pull request stood when the Mac last read it; None before it did."""
    row = database.execute(
        "SELECT pr_state FROM mac_pull_request_reads WHERE job_id=?", (job_id,)
    ).fetchone()
    return row[0] if row else None
