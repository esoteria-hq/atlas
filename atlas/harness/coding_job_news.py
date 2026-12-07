"""News of the run's coding jobs, worded for the model: how each ended, with its branch, the commits
it made, its pull request (or why nothing was pushed), where its full transcript was written, the
screenshots and recordings its summary names and its coding agent's summary."""

import sqlite3

from atlas import files_computer
from atlas.coding_agent_kinds import AGENT_NAMES, MAC
from atlas.coding_job_results import Result
from atlas.store import coding_jobs, tasks
from atlas.store.coding_jobs import Job
from atlas.text_security import redact
from atlas.tools.registry import SEND_TO_USER

WOKEN = (
    "[Atlas note, not from the user] A coding job has ended, above. Pick the work back up: review "
    "the result, then either keep going or wrap up (a job the user stopped ends that work). If "
    "this result is genuinely new and relevant to the user, or the user asked to be told when "
    f"this finished, tell them with a {SEND_TO_USER}. Lead with the concrete thing that "
    'finished, not a bare pronoun like "That" (they cannot see the job). If it is stale, '
    "irrelevant, already handled, or a duplicate, and the user was not waiting on it, just stay "
    f"silent and end the turn with no {SEND_TO_USER} rather than narrating it."
)
NAMED_IN_THE_NOTE = 20
_COMMITS_NAMED = 10
RUNAWAY = 20
RUNAWAY_NOTICE = (
    " Runaway notice: this job has now run {runs} times in a row with nobody in a chat starting"
    " any of them. Don't send it more work on your own; tell the user and let them decide."
)
_STARTERS: dict[str, str] = {
    "chat": "a chat with the user",
    "compose": "Compose",
    "job": "a routine's run",
    "event": "a Wake-up",
    "round": "the hourly Round",
}
_ASKS = (
    "\nIt ended its turn asking the user: {question}\nAsk the user with a question card"
    " (SendToUser widget) in their words, then send their answer to this job with reply."
)
_USERS_COMMITS = (
    "\nAtlas's push also took {count} of the user's own commits that weren't on the remote yet: the"
    " Work branch started on top of them."
)

# A job on the user's computer has no sign-in: a push it tried itself, as a prompt may have told
# it to, fails whatever the remote is.
_ATLAS_PUSHES = (
    "\nSay how the push went from Atlas's words here, never the job's summary: the job has no"
    " sign-in, so a push it tried itself fails, which says nothing of the remote."
)

_LIST_IT = (
    "\nIf you tell the user about it, list its job_id in SendToUser coding_jobs, so its card shows"
    " under your words."
)


_CHATS_JOBS = (
    "<coding_jobs>\nThis chat's coding jobs; list one in SendToUser coding_jobs whenever you talk"
    " about it, so its card shows:"
)


def in_the_chat(connection: sqlite3.Connection, session_id: str) -> str:
    """The chat's coding jobs (launched or watched in it) that aren't archived, the newest
    `NAMED_IN_THE_NOTE`, one line each with its id, title and state, for its Task note; "" for a
    chat with none."""
    listed = [job for job in coding_jobs.in_the_chat(connection, session_id) if not job.archived_at]
    if not listed:
        return ""
    named = listed[-NAMED_IN_THE_NOTE:]
    lines = [f"- {job.job_id}: {job.title} ({job.state})" for job in named]
    if more := len(listed) - len(named):
        lines.append(f"- and {more} older; CodingAgent list finds them")
    return "\n".join([_CHATS_JOBS, *lines, "</coding_jobs>"])


def take(connection: sqlite3.Connection, task_id: str) -> list[str]:
    """One line for each coding job whose end the task's run hasn't been told, and for each job its
    chat watches whose run ended untold, now counted as told."""
    own = coding_jobs.take_news(connection, task_id)
    task = tasks.find(connection, task_id)
    watched = coding_jobs.take_watched(connection, task.session_id) if task else []
    return [
        f"{coding_jobs.NEWS_LEAD}{job.title}” {coding_jobs.news_names(job.job_id)}"
        f" {AGENT_NAMES.get(job.agent, job.agent)})"
        f" {_ended(job, job.result, watched=job in watched)}{_LIST_IT}]"
        for job in [*own, *watched]
        if job.result is not None
    ]


def _started_by(job: Job, *, watched: bool) -> str:
    said = ""
    if watched:
        by = _STARTERS.get(job.run_by or "", "Atlas's own work")
        said = (
            f" You watch this job; another chat or work started it, and this run was started by"
            f" {by}, so it is not the answer to anything you sent."
        )
    if job.unattended_runs >= RUNAWAY:
        said += RUNAWAY_NOTICE.format(runs=job.unattended_runs)
    return said


def _ended(job: Job, result: Result, *, watched: bool = False) -> str:
    said = f"ended: {result.state}." + _started_by(job, watched=watched)
    if result.error:
        said += f" Why: {redact(result.error)}"
    branch = result.branch or job.work_branch
    if branch:
        said += f"\nBranch: {branch}, in {job.project}."
    if result.commits:
        named = [f"- {sha[:7]} {subject}" for sha, subject in result.commits[:_COMMITS_NAMED]]
        more = len(result.commits) - _COMMITS_NAMED
        said += f"\nCommits ({len(result.commits)}):\n" + "\n".join(named)
        said += f"\n- and {more} more" if more > 0 else ""
    else:
        said += "\nNo commits."
    if result.pr_url:
        said += f"\nPull request: {result.pr_url} (Atlas opened it with the job's summary)."
    if result.not_pushed:
        said += f"\n{result.not_pushed}"
    if result.pushed_users_commits:
        said += _USERS_COMMITS.format(count=result.pushed_users_commits)
    if job.place == MAC and (result.pr_url or result.not_pushed):
        said += _ATLAS_PUSHES
    if result.transcript and job.place == MAC:
        said += (
            f"\nTranscript: {result.transcript} on the user's {files_computer.coding_computer()}"
            " (JSONL, the coding agent's own events, one a line; its final report is near the end)."
        )
    elif result.transcript:
        said += (
            f"\nTranscript: {result.transcript} on the cloud computer (JSONL, one message a line;"
            " its final report is the last line)."
        )
    if result.changes:
        counted = result.changes
        said += f"\nChanges: +{counted.added} −{counted.removed}, {counted.files} files."
    if result.artifacts:
        where = (
            f"the user's {files_computer.coding_computer()}"
            if job.place == MAC
            else "the cloud computer"
        )
        said += (
            f"\nScreenshots and recordings it saved, on {where} (attach the ones that show the"
            " user its work by their paths exactly as written here; its card shows them too): "
            + ", ".join(each.path for each in result.artifacts)
            + "."
        )
    summary = redact(result.summary).strip()
    said += f"\nIts summary:\n{summary}" if summary else "\nIt left no summary."
    if result.question:
        said += _ASKS.format(question=redact(result.question))
    return said
