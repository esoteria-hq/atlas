"""The Trail's record of each coding job Atlas launched (`store.coding_jobs`), worded for What Atlas
did."""

import sqlite3

from atlas.config_coding_agents import agent_display_name
from atlas.store import coding_jobs, github_events
from atlas.store.github_events import SetAside
from atlas.store.trail import (
    By,
    Entry,
    Link,
    link_of_session,
    links,
    root_sessions,
    routine_tasks,
    session_sources,
)

CODING_JOB = "coding:"
PULL_REQUEST = "coding-pr:"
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
    tasks = {job.task_id for job in jobs}
    roots = root_sessions(database, tasks)
    routines_by_task = routine_tasks(database, tasks)
    sources = session_sources(database, set(roots.values()))
    pages = links(database)
    opened: dict[str, tuple[str, float]] = {
        job_id: (url, at)
        for job_id, url, at in database.execute(
            "SELECT job_id, pr_url, opened_at FROM coding_job_repositories"
            " WHERE pr_url IS NOT NULL AND opened_at IS NOT NULL"
        ).fetchall()
    }
    entries: list[Entry] = []
    for job in jobs:
        root_session = roots.get(job.task_id, "")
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
        agent = agent_display_name(job.agent)
        entries.append(
            Entry(
                id=CODING_JOB + job.job_id,
                kind="did",
                at=job.started_at,
                text=f"Handed “{job.title}” to {agent}",
                detail=" · ".join(part for part in detail if part),
                origin="coding_job",
                link=link_of_session(pages, sources.get(root_session), root_session),
                session_id=root_session or None,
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
                    link=link_of_session(pages, sources.get(root_session), root_session),
                    out=True,
                    by=_said_so(routines_by_task, job.task_id, sources.get(root_session)),
                    went_without_card=True,
                    session_id=root_session or None,
                )
            )
    return entries


def _said_so(routines_by_task: dict[str, tuple[str, str]], task_id: str, source: str | None) -> By:
    if source == "chat":
        return By("asked")
    routine = routines_by_task.get(task_id)
    if routine is not None:
        return By("routine", routine[1])
    return By("own")


def news_set_aside(database: sqlite3.Connection) -> list[Entry]:
    items = github_events.set_aside_for_routines(database)
    if not items:
        return []
    jobs = [(news, coding_jobs.find(database, news.job_id)) for news in items]
    routines_by_task = routine_tasks(database, {job.task_id for _, job in jobs if job})
    entries: list[Entry] = []
    for news, job in jobs:
        routine = routines_by_task.get(job.task_id) if job else None
        if job is None or routine is None:
            continue
        entries.append(
            Entry(
                id=SET_ASIDE + news.receipt_id,
                kind="did",
                at=news.received_at,
                text=f"Set aside GitHub's news of “{job.title}”'s pull request",
                detail=f"Its routine {routine[1]} is {_OFF[news.because]}, so nothing followed"
                " the coding job up",
                origin="coding_job",
                link=Link("routines"),
            )
        )
    return entries
