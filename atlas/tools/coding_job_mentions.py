"""What a chat message says of its coding jobs, checked in code as `card_claims` checks claims of a
card."""

import json
import re
import sqlite3
from collections.abc import Sequence
from typing import cast

from atlas.store import coding_jobs
from atlas.store.coding_jobs import Job
from atlas.store.sessions import Message, active_messages
from atlas.tools.toolsets import CODING_AGENT

# Words that talk about a coding job of the chat without naming which, in any turn.
_A_CODING_JOB = re.compile(r"\bcoding jobs?\b", re.IGNORECASE)
# Words that do so only in a turn that worked on a coding job: elsewhere "the job" is anyone's,
# a prospect's new job among them (ticket 33, the Mac run's case 6).
_THE_JOB = re.compile(r"\b(?:the|that|this|both) jobs?\b", re.IGNORECASE)
# A job's id as Atlas makes them, and the folders jobs work in, on the Mac or the cloud computer,
# a Mac job's temporary folder among them (`jobTemp`, desktop/src/main/coding-jobs/box.ts).
_INTERNAL = re.compile(
    r"\bjob-[0-9a-f]{8,}\b|\bcoding-jobs/|(?:/private)?/tmp/atlas-[0-9a-f]{12}\b", re.IGNORECASE
)


def job_words_refused(
    database: sqlite3.Connection, session_id: str, content: str, listed: Sequence[str]
) -> str | None:
    """Why a message of the chat `session_id` saying `content`, listing the jobs `listed`, can't go:
    it holds a job's id or folder (`internal`), or talks about a job it doesn't list (`unlisted`).
    None when it may."""
    return internal(database, session_id, content) or unlisted(
        database, session_id, content, listed
    )


def unlisted(
    database: sqlite3.Connection, session_id: str, content: str, listed: Sequence[str]
) -> str | None:
    """Why a message of the chat `session_id` saying `content`, listing the jobs `listed`, can't go:
    it names one of the chat's jobs by its title and doesn't list it, or talks about a job and lists
    none: as "a coding job", or as "the job" in a turn that worked on one (`_worked_on_a_job`). None
    when it may."""
    jobs = [job for job in coding_jobs.in_the_chat(database, session_id) if not job.deleted_at]
    if not jobs:
        return None
    lowered = content.lower()
    named = [job for job in jobs if job.title.strip() and job.title.lower() in lowered]
    if missing := [job for job in named if job.job_id not in listed]:
        return _list_them(missing)
    if not listed and (
        _A_CODING_JOB.search(content)
        or (_THE_JOB.search(content) and _worked_on_a_job(database, session_id))
    ):
        return _list_them([job for job in jobs if not job.archived_at][-3:] or jobs[-1:])
    return None


def _worked_on_a_job(database: sqlite3.Connection, session_id: str) -> bool:
    turn = _this_turn(active_messages(database, session_id))
    return any(message.tool_name == CODING_AGENT for message in turn) or any(
        coding_jobs.NEWS_LEAD in note.evidence or coding_jobs.NEWS_LEAD in note.news
        for message in turn
        for note in message.notes
    )


def jobs_worked_on(database: sqlite3.Connection, session_id: str) -> tuple[str, ...]:
    """The chat's coding jobs the turn going on worked on, oldest first: each a CodingAgent call of
    the turn answered about (launched, read, replied to, stopped), or whose end the turn heard."""
    turn = _this_turn(active_messages(database, session_id))
    answered = {
        job_id
        for message in turn
        if message.tool_name == CODING_AGENT
        for job_id in [_job_of(message.content)]
        if job_id
    }
    heard = " ".join(
        note.evidence + note.news
        for message in turn
        for note in message.notes
        if coding_jobs.NEWS_LEAD in note.evidence or coding_jobs.NEWS_LEAD in note.news
    )
    return tuple(
        job.job_id
        for job in coding_jobs.in_the_chat(database, session_id)
        if job.job_id in answered or coding_jobs.news_names(job.job_id) in heard
    )


def _job_of(result: str) -> str | None:
    try:
        parsed: object = json.loads(result)
    except ValueError:
        return None
    job_id = cast(dict[str, object], parsed).get("job_id") if isinstance(parsed, dict) else None
    return job_id if isinstance(job_id, str) else None


def _this_turn(history: Sequence[Message]) -> Sequence[Message]:
    opened = [
        at
        for at, message in enumerate(history)
        if message.role == "user" and not message.display_metadata.out_of_band
    ]
    return history[opened[-1] :] if opened else history


def internal(database: sqlite3.Connection, session_id: str, content: str) -> str | None:
    """Why `content` can't go: it holds a coding job's id or folder. None when it holds neither."""
    ids = [job.job_id for job in coding_jobs.in_the_chat(database, session_id)]
    found = _INTERNAL.search(content) or next(
        (match for job_id in ids if (match := re.search(re.escape(job_id), content))), None
    )
    if found is None:
        return None
    return (
        f"content holds {found.group(0)!r}, a coding job's id or folder, which means nothing to "
        "the user, so nothing was sent. Call the job by its title, say where its work is in words "
        "(its new project on the user's Mac or on your cloud computer, or its Repository), and "
        "list it in coding_jobs: its card's Open shows the files."
    )


def _list_them(jobs: Sequence[Job]) -> str:
    named = "; ".join(f"{job.job_id} (“{job.title}”)" for job in jobs)
    return (
        "content talks about a coding job of this chat but coding_jobs doesn't list it, so "
        "nothing was sent. Send it again with the job it's about in coding_jobs, so its card "
        f"shows under your words: {named}."
    )
