"""GitHub's news of a coding job's pull request wakes the run that owns the job, at once (each
pass): its task hears it on its newest tool result while it works, or in its Task note when woken
from waiting on its coding jobs or background commands. When that task has ended, the chat's turn
going on hears it instead; with none, Atlas starts a turn of its own in that chat, its words for the
model alone (as a click on a chat card does, `chat_wakes`), whose run follows the same job up with
`reply`, taking it over as a typed follow-up does. A turn waiting on the user's answer hears it
once they answer. A job a routine's run launched, once that run ended, is followed up by the
routine's next run, started for the delivery (`github:<delivery id>`, so a delivery starts the
routine once however it is reached) and taking the job over in its turn: following up the
routine's own job finishes the work it was asked for. Nothing is told of a job the user stopped,
of one no chat or routine launched (a Wake-up's, the Coordinator's) once its run ended, or of a
routine's job once the routine is deleted, paused or off, which the Trail says."""

import sqlite3

from atlas.api import chat_wakes
from atlas.harness.agent import Agent
from atlas.proactive import scheduler
from atlas.store import background_commands, coding_jobs, github_events, routines, sessions, tasks
from atlas.store.db import transaction

# The waits the news wakes a task from: on its coding jobs, or its background commands.
_WOKEN_FROM = (coding_jobs.WAIT, background_commands.WAIT)


def wake(agent: Agent, database: sqlite3.Connection, *, now: float) -> None:
    by_job: dict[str, list[github_events.News]] = {}
    for each in github_events.untold(database):
        by_job.setdefault(each.job_id, []).append(each)
    for job_id, news in by_job.items():
        receipts = [each.receipt_id for each in news]
        owner = tasks.find(database, news[-1].tell_task_id)
        job = coding_jobs.find(database, job_id)
        if news[-1].dropped or owner is None or job is None:
            with transaction(database):
                github_events.set_aside(database, receipts)
            continue
        with transaction(database):
            if tasks.terminal(owner):
                source = sessions.sources(database, [owner.session_id]).get(owner.session_id)
                if source == "chat":
                    told = (
                        "[Atlas note, not from the user] GitHub told Atlas of news on the pull"
                        f" request of the coding job “{job.title}” (job_id {job.job_id}); it is in"
                        " the Task note."
                    )
                    owner = chat_wakes.turn_to_tell(
                        agent, database, owner.session_id, told, now=now
                    )
                else:
                    owner = _routines_run(agent, database, owner, job, news, now)
                    if owner is None:
                        continue
            github_events.tell(database, receipts, owner.id)
        if owner.status == "waiting" and owner.wait_reason in _WOKEN_FROM:
            tasks.wake_waiting(database, [owner.id], str(owner.wait_reason), now=now)


def _routines_run(
    agent: Agent,
    database: sqlite3.Connection,
    ended: tasks.Task,
    job: coding_jobs.Job,
    news: list[github_events.News],
    now: float,
) -> tasks.Task | None:
    """The run of the routine whose run `ended` was that follows the job up: its next run,
    started for the delivery, or the one that delivery already started or joined. None when the
    queue is full (the news waits for the next pass), or when nobody will hear it: no routine's
    run launched the job, or the routine is deleted, paused or off (the news set aside, why kept
    for the Trail). In the caller's transaction."""
    receipts = [each.receipt_id for each in news]
    routine = routines.of_task(database, ended.id)
    if routine is None:
        github_events.set_aside(database, receipts)
        return None
    told = (
        f"[Atlas note, not from the user] GitHub told Atlas of news on the pull request of the "
        f"coding job “{job.title}” (job_id {job.job_id}) an earlier run of this routine launched;"
        " it is in the Task note. Following it up finishes the work that run started."
    )
    admitted = scheduler.enqueue(
        agent,
        database,
        routine,
        now,
        occurrence=github_events.OCCURRENCE + news[-1].delivery_id,
        change=told,
    )
    if admitted.status == "saturated":
        return None
    run = tasks.find(database, admitted.task_id) if admitted.task_id else None
    if run is None or tasks.terminal(run):
        off: github_events.SetAside = (
            "deleted" if routine.deleted else "paused" if not routine.enabled else "off"
        )
        github_events.set_aside(database, receipts, off if admitted.status == "off" else None)
        return None
    return run
