"""The Trail's record of each coding job Atlas launched (`store.coding_jobs`), worded for What Atlas
did: who it was handed to, and how it stands, where its repository is, its Work branch, the
commits it made, and the pull request the server opened for it (or that nothing was pushed). Its
row opens the chat it was launched from. A launch is work inside Atlas, as a Subagent's start is,
so it is never one of Home's Results; the pull request a job opened with no card is one, a row of
its own on the day it opened, tagged Answer as nothing in it points to money (round-2 decision 9),
what let it go the launch's say-so: the user's ask in a chat, their routine, or Atlas's own work.
GitHub's news of a routine's job that nobody followed up,
because the routine is deleted, paused or off, is a row of its own. No network and no model."""

import sqlite3

from atlas.coding_agent_kinds import AGENT_NAMES
from atlas.store import coding_jobs, github_events, routines
from atlas.store.github_events import SetAside
from atlas.store.trail import By, Entry, Link, place_of_session, places

# A record's id is this and the job's id.
CODING_JOB = "coding:"
# A pull request's record's id is this and the job's id.
PULL_REQUEST = "coding-pr:"
# A set-aside news record's id is this and its receipt's id.
SET_ASIDE = "github-news:"
_OFF: dict[SetAside, str] = {
    "deleted": "deleted",
    "paused": "paused",
    "off": "off: stuck or past its end",
}
_STATES = {
    "done": "Done",
    "failed": "Failed",
    "stopped": "Stopped",
    "unknown": "Ended, outcome unknown",
}


def coding_jobs_launched(database: sqlite3.Connection) -> list[Entry]:
    """Each coding job, as of its launch."""
    jobs = coding_jobs.every(database)
    if not jobs:
        return []
    sessions = dict(database.execute("SELECT id, session_id FROM tasks").fetchall())
    sources = dict(database.execute("SELECT id, source FROM sessions").fetchall())
    pages = places(database)
    opened: dict[str, tuple[str, float]] = {
        job_id: (url, at)
        for job_id, url, at in database.execute(
            "SELECT job_id, pr_url, opened_at FROM coding_job_repositories"
            " WHERE pr_url IS NOT NULL AND opened_at IS NOT NULL"
        ).fetchall()
    }
    entries: list[Entry] = []
    for job in jobs:
        session_id = sessions.get(job.task_id, "")
        result = job.result
        state = _STATES.get(result.state, "Working") if result else "Working"
        commits = len(result.commits) if result else 0
        detail = [state, job.repo, (result.branch if result else None) or job.work_branch]
        if commits:
            detail.append(f"{commits} commit" + ("" if commits == 1 else "s"))
        if result and result.pr_url:
            detail.append(f"pull request {result.pr_url}")
        elif result and result.not_pushed:
            detail.append("not pushed")
        agent = AGENT_NAMES.get(job.agent, job.agent)
        entries.append(
            Entry(
                id=CODING_JOB + job.job_id,
                kind="did",
                at=job.started_at,
                text=f"Handed “{job.title}” to {agent}",
                detail=" · ".join(part for part in detail if part),
                origin="coding_job",
                link=place_of_session(pages, sources.get(session_id), session_id).link,
            )
        )
        if job.job_id in opened:
            url, at = opened[job.job_id]
            entries.append(
                Entry(
                    id=PULL_REQUEST + job.job_id,
                    kind="did",
                    at=at,
                    text=f"Opened the pull request for “{job.title}”",
                    detail=url,
                    origin="coding_job",
                    link=place_of_session(pages, sources.get(session_id), session_id).link,
                    out=True,
                    by=_said_so(database, job.task_id, sources.get(session_id)),
                    went_without_card=True,
                )
            )
    return entries


def _said_so(database: sqlite3.Connection, task_id: str, source: str | None) -> By:
    """What let a job's pull request go with no card: the launch the user asked for in a chat,
    their routine's, or Atlas's own work's."""
    if source == "chat":
        return By("asked")
    routine = routines.of_task(database, task_id)
    if routine is not None:
        return By("routine", routine.name)
    return By("own")


def news_set_aside(database: sqlite3.Connection) -> list[Entry]:
    """Each GitHub news of a routine's coding job that nobody followed up, and why."""
    entries: list[Entry] = []
    for news in github_events.set_aside_for_routines(database):
        job = coding_jobs.find(database, news.job_id)
        routine = routines.of_task(database, job.task_id) if job else None
        if job is None or routine is None:
            continue
        entries.append(
            Entry(
                id=SET_ASIDE + news.receipt_id,
                kind="did",
                at=news.received_at,
                text=f"Set aside GitHub's news of “{job.title}”'s pull request",
                detail=f"Its routine {routine.name} is {_OFF[news.because]}, so nothing followed"
                " the coding job up",
                origin="coding_job",
                link=Link("routines"),
            )
        )
    return entries
