"""What `CodingAgent` keeps and shows of a coding job wherever it runs, the cloud computer or the
user's Mac (`coding_on_the_mac`): the job followed once launched, found by its id in this chat
(or, in a routine's run, among the jobs its routine's runs launched), and as the model reads it."""

from atlas.coding_agent_kinds import LONGEST_JOB
from atlas.coding_job_results import Artifact, Result
from atlas.config_coding_agents import agent_display_name
from atlas.integrations.cloud_computer_coding import ReplyMode
from atlas.store import coding_jobs
from atlas.store.coding_jobs import Job
from atlas.tools.arguments import flag, text
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

READ_ALLOWANCE = 600
REPLY_MODES: tuple[ReplyMode, ...] = ("queue", "steer", "interrupt")
SHOW_ITS_CARD = (
    " Tell the user you've handed it to a coding job in a text SendToUser that lists its job_id"
    " in coding_jobs,"
    " which shows its card under your words, and list it again each time you mention the job."
)
_TITLE_CHARS = 80


def named(args: JsonObject, context: ToolContext, *, acts: bool) -> Job | str:
    """The job `job_id` names, any the user has but a deleted one: reading it is open, acting on
    one this chat didn't launch or adopt needs `confirm` (the user asked for that job by name);
    else the error the model reads."""
    job_id = text(args, "job_id")
    if job_id is None:
        return tool_error("Give the job_id, from launch or list.")
    mine = coding_jobs.launched_here(context.database, job_id, context.session_id)
    if mine is not None:
        return mine
    job = coding_jobs.find(context.database, job_id)
    if job is None or job.deleted_at is not None:
        return tool_error(f"No coding job {job_id} exists. List them with list.")
    if acts and not flag(args, "confirm"):
        return tool_error(
            f"Coding job {job_id} wasn't launched in this chat. Act on it only when the user asked"
            " for that job, then call again with confirm: true."
        )
    return job


def reply_mode(args: JsonObject) -> ReplyMode | None:
    """How a follow-up reaches a working job: `mode`, else the legacy `interrupt: true`,
    else queued after its current turn; None for a mode there is no such."""
    mode = text(args, "mode")
    if mode is None:
        return "interrupt" if flag(args, "interrupt") else "queue"
    return next((each for each in REPLY_MODES if each == mode), None)


def follow(job: Job, context: ToolContext) -> None:
    """Keep the job just launched, followed until its run is told how it ended."""
    coding_jobs.started(
        context.database, job, give_up_at=job.started_at + LONGEST_JOB + READ_ALLOWANCE
    )


def shown(job: Job, result: Result | None) -> JsonObject:
    """The job as the model reads it, with its state, branch, pull request and
    change counts (none yet while nothing read them, as on the user's Mac until its end)."""
    said: JsonObject = {
        "job_id": job.job_id,
        "title": job.title,
        "agent": agent_display_name(job.agent),
        "where": job.place,
        "project": job.project,
        "state": result.state if result else "working",
        "branch": (result.branch if result else None) or job.work_branch,
    }
    counts = (result.changes if result else None) or job.counts
    if counts is not None:
        said["changes"] = {"added": counts.added, "removed": counts.removed, "files": counts.files}
    if job.archived_at is not None:
        said["archived"] = True
    if job.model:
        said["model"] = job.model
    if result is not None:
        said["commits"] = [{"sha": sha, "subject": subject} for sha, subject in result.commits]
        if result.summary:
            said["summary"] = result.summary
        if result.error:
            said["error"] = result.error
        if result.pr_url:
            said["pr_url"] = result.pr_url
        if result.not_pushed:
            said["not_pushed"] = result.not_pushed
        if result.pushed_users_commits:
            said["pushed_users_commits"] = result.pushed_users_commits
        if result.transcript:
            said["transcript"] = result.transcript
        if result.artifacts:
            said["artifacts"] = [artifact(each) for each in result.artifacts]
        if result.question:
            said["question"] = result.question
    return said


def launch_message(title: str, agent: str, where: str, result: Result | None) -> str:
    """What a launch's result says: the job started `where`, or, while the machine there already
    runs as many of its coding agent's jobs as it may, that it waits its turn and starts on its
    own, so the model neither launches it again nor waits for it. What the start said up front
    of its end (`not_pushed`, as gh signed out on the user's computer) is passed on now, while
    the user can still fix it."""
    if result is not None and result.state == "waiting":
        said = (
            f"Launched the coding job “{title}” with {agent} {where}. It waits its turn: that"
            f" computer already runs as many of {agent}'s jobs as it may, and this one starts on"
            " its own when one of them ends. Don't launch it again or wait for it: you're woken"
            " with its result when it ends, so don't poll it with get. Never push its branch or"
            " open a pull request yourself (Atlas handles GitHub pushes, PRs, and"
            " publish_repository)."
        )
    else:
        said = (
            f"Started the coding job “{title}” with {agent} {where}. It works on its own: you're"
            " woken with its result when it ends, so don't poll it with get. Never push its branch"
            " or open a pull request yourself (Atlas handles GitHub pushes, PRs, and"
            " publish_repository)."
        )
    if result is not None and result.not_pushed:
        said += f" {result.not_pushed} Pass this on to the user in the same message."
    return said


def artifact(each: Artifact) -> JsonObject:
    return {"path": each.path, "kind": each.kind, "bytes": each.bytes}


def title_of(prompt: str) -> str:
    first = prompt.strip().splitlines()[0]
    return first if len(first) <= _TITLE_CHARS else first[: _TITLE_CHARS - 1].rstrip() + "…"
