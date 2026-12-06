"""`CodingAgent`'s actions that ask one job where it runs: `get` (how it stands), `reply` (more
work, the replying run then waiting on it as after a launch, taking over an ended job an earlier
task launched), `cancel`, `dump` (its full transcript to a file), `delete` and
`publish_repository` (a new project's work made a Repository on the user's GitHub). A job on the
user's Mac is asked there (`coding_on_the_mac`). `heard` keeps what a receipt says, a launch's
included (`coding_job_launch`)."""

import contextlib
import json

from atlas import files_computer
from atlas.coding_agent_kinds import KINDS, MAC, CodingAgentName, NoModel
from atlas.coding_job_results import ENDED, Result
from atlas.connections import coding_job_github
from atlas.connections.coding_job_github import REPOSITORY_NAME, NotMade, NotPushed
from atlas.connections.reach import reachable
from atlas.integrations.cloud_computer import CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_coding import (
    CodingJobReceipt,
    ModelRelay,
    ReplyMode,
    TakenFrom,
)
from atlas.integrations.cloud_computer_types import Asker
from atlas.integrations.coding_agents import (
    CodingAgentDriver,
    FollowUp,
    driver,
    model_relay_address,
)
from atlas.integrations.errors import ProviderError
from atlas.store import coding_job_repositories, coding_job_tokens, coding_jobs, task_folders, tasks
from atlas.store.coding_job_repositories import JobRepository
from atlas.store.coding_jobs import Job
from atlas.tools import coding_attachments, coding_on_the_mac
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import (
    STOPPED,
    Stopped,
    ask_whole_cloud_computer,
    saved_secrets,
)
from atlas.tools.coding_agent_choice import secrets_for, switched_off
from atlas.tools.coding_job_views import (
    LONGEST_JOB,
    READ_ALLOWANCE,
    reply_mode,
    shown,
)
from atlas.tools.coding_job_views import named as named_job
from atlas.tools.coding_repositories import NEW_REPOSITORIES
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# What a follow-up's mode did, as the run tells the user.
_SENT: dict[ReplyMode, str] = {
    "queue": "queued after its current turn",
    "steer": "steered into its running turn at its next step",
    "interrupt": "its running turn stopped first",
}
NO_RELAY = (
    "Atlas's coding agent can't reach Atlas's model from here: this server has no public address"
    " for its model relay. Tell the user coding jobs aren't set up yet."
)


async def get(args: JsonObject, context: ToolContext) -> str:
    job = named_job(args, context, acts=False)
    if isinstance(job, str):
        return job
    if job.place == MAC:
        return await coding_on_the_mac.get(job, context)
    if job.result is not None:
        return json.dumps(shown(job, job.result), ensure_ascii=False)
    owner = _owner(job, context)
    try:
        receipt = await ask_whole_cloud_computer(
            context,
            lambda computer, _asker: job_driver(computer, job.agent, context).status_if_awake(
                job.job_id, owner
            ),
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(shown(job, await heard(job, receipt, context)), ensure_ascii=False)


async def cancel(args: JsonObject, context: ToolContext) -> str:
    job = named_job(args, context, acts=True)
    if isinstance(job, str):
        return job
    if job.result is not None:
        return json.dumps(shown(job, job.result), ensure_ascii=False)
    if job.place == MAC:
        return await coding_on_the_mac.cancel(job, context)
    owner = _owner(job, context)
    try:
        receipt = await ask_whole_cloud_computer(
            context,
            lambda computer, _asker: job_driver(computer, job.agent, context).cancel(
                job.job_id, owner
            ),
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(shown(job, await heard(job, receipt, context)), ensure_ascii=False)


def without_a_model(
    agent: CodingAgentName, context: ToolContext, nothing: str, *, on_the_mac: bool
) -> str | None:
    """The call's error, saying `nothing` happened, when the model relay can't call a model
    for Atlas's coding agent now (on a subscription with no key); None for a coding agent it
    doesn't serve, or when it can."""
    if not KINDS[agent].relayed or context.coding_wire is None:
        return None
    wire = context.coding_wire(on_the_mac)
    return tool_error(f"{nothing} {wire.said}") if isinstance(wire, NoModel) else None


async def reply(args: JsonObject, context: ToolContext) -> str:
    """Send the job more work as `mode` says: after its current turn (queue), into its running
    turn at its next step (steer), or ending that turn first (interrupt; the legacy
    `interrupt: true` too). A job whose turn ended works again, given a fresh token, and is the
    replying task's from then on, so that run is woken when the follow-up ends, as after a
    launch."""
    job = named_job(args, context, acts=True)
    if isinstance(job, str):
        return job
    if (off := switched_off(job.agent, its_job=True)) is not None:
        return tool_error(off)
    prompt = text(args, "prompt")
    if prompt is None:
        return tool_error("Give the follow-up's `prompt`: the more work, in full.")
    mode = reply_mode(args)
    if mode is None:
        return tool_error("`mode` is queue, steer or interrupt.")
    on_the_mac = job.place == MAC
    if refused := without_a_model(job.agent, context, "Nothing was sent.", on_the_mac=on_the_mac):
        return refused
    if job.place == MAC:
        return await coding_on_the_mac.reply(job, args, context)
    named = coding_attachments.named(args)
    if isinstance(named, str):
        return named
    task = context.task
    if task is None:
        return tool_error("A follow-up needs a task to belong to.")
    attachments = await coding_attachments.handed(*named, context)
    if isinstance(attachments, str):
        return attachments
    relayed = KINDS[job.agent].relayed
    relay = await model_relay_address() if relayed else None
    if relayed and relay is None:
        return tool_error(NO_RELAY)
    now = context.clock().timestamp()
    ended = job.result is not None or job.state in ENDED
    held = tasks.find(context.database, job.runs_as) if ended and job.runs_as != task.id else None
    taken_from = TakenFrom(held.id, held.session_id) if held else None
    token = None
    if relay is not None:
        token = coding_job_tokens.mint(
            context.database, job_id=job.job_id, task_id=task.id, now=now
        )
    saved = saved_secrets(context) if job.secret_names else {}
    follow_up = FollowUp(
        prompt,
        mode,
        ModelRelay(relay, token) if relay is not None and token is not None else None,
        attachments,
        taken_from,
        secrets={name: saved[name] for name in job.secret_names if name in saved} or None,
    )
    owner = None if taken_from else _owner(job, context)
    try:
        receipt = await ask_whole_cloud_computer(
            context,
            lambda computer, asker: job_driver(computer, job.agent, context).reply(
                job.job_id, follow_up, owner or asker
            ),
        )
    except (CloudComputerError, Stopped) as error:
        if token is not None:
            coding_job_tokens.revoke_one(context.database, token, now=now)
        return tool_error(STOPPED if isinstance(error, Stopped) else str(error))
    if ended:
        coding_jobs.followed_up(
            context.database,
            job.job_id,
            task_id=task.id,
            give_up_at=now + LONGEST_JOB + READ_ALLOWANCE,
        )
    again = coding_jobs.find(context.database, job.job_id)
    assert again is not None
    result = await heard(again, receipt, context)
    return json.dumps(
        {
            **shown(again, result),
            "message": f"Sent the follow-up to the coding job “{again.title}” ({_SENT[mode]})."
            " It carries on on its own branch: you're woken with its result when it ends, so"
            " don't poll it with get. Tell the user what you sent.",
        },
        ensure_ascii=False,
    )


async def dump(args: JsonObject, context: ToolContext) -> str:
    """The job's full transcript in a file on the cloud computer: written when it ended, or
    written now for a job still working."""
    job = named_job(args, context, acts=False)
    if isinstance(job, str):
        return job
    if job.place == MAC:
        return await coding_on_the_mac.dump(job, context)
    read = (
        "Read it with Read, or search it with SearchFiles (JSONL, one message a line: its words,"
        " reasoning, and each tool it ran with what it was given and what came back); its final"
        " report is the last line, so Read it with a negative offset. A command on it is refused,"
        " as anything in the job's folder."
    )
    if job.result is not None and job.result.transcript:
        return json.dumps(
            {"job_id": job.job_id, "path": job.result.transcript, "message": read},
            ensure_ascii=False,
        )
    owner = _owner(job, context)
    try:
        dumped = await ask_whole_cloud_computer(
            context,
            lambda computer, _asker: job_driver(computer, job.agent, context).dump(
                job.job_id, owner
            ),
        )
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    return json.dumps(
        {"job_id": job.job_id, "path": dumped.path, "bytes": dumped.bytes, "message": read},
        ensure_ascii=False,
    )


async def delete(args: JsonObject, context: ToolContext) -> str:
    """Delete, only after the user said yes in a question card: a job still working is
    stopped first, its folder and files removed where it ran; its pull request and, for a
    Project folder's job, the branch it ended on in the project stay. A job on a Mac that didn't
    remove its folder isn't deleted, so asking again finishes it."""
    job = named_job(args, context, acts=True)
    if isinstance(job, str):
        return job
    if not flag(args, "confirm"):
        return tool_error(
            "Deleting a coding job can't be undone: ask the user in a question card first, then"
            " call again with confirm: true."
        )
    if not job.ended:
        stopped = await cancel({"job_id": job.job_id, "confirm": True}, context)
        if '"error"' in stopped and coding_jobs.find(context.database, job.job_id) is None:
            return stopped
    if job.place == MAC:
        if (refused := await coding_on_the_mac.remove(job, context)) is not None:
            return refused
    elif isinstance(context.cloud_computer, CloudComputer):
        folder = f"{NEW_REPOSITORIES}/{job.job_id}"
        with contextlib.suppress(CloudComputerError, Stopped):
            await ask_whole_cloud_computer(
                context,
                lambda computer, asker: computer.run(f"rm -rf {folder} {folder}.*", 120, asker),
            )
    coding_jobs.deleted(context.database, job.job_id, now=context.clock().timestamp())
    kept = coding_job_repositories.find(context.database, job.job_id)
    pull_request = f" Its pull request {kept.pr_url} stays open." if kept and kept.pr_url else ""
    ended_on = (job.result.branch if job.result else None) or f"atlas/{job.job_id}"
    branch = (
        files_computer.coding_said(
            " Its folder on the user's Mac is removed; its branch {ended_on} stays in the project"
            " {repo}."
        ).format(ended_on=ended_on, repo=job.repo)
        if job.folder is not None
        else ""
    )
    return json.dumps(
        {"job_id": job.job_id, "deleted": True, "message": "Deleted." + branch + pull_request},
        ensure_ascii=False,
    )


async def publish_repository(args: JsonObject, context: ToolContext) -> str:
    """publish_repository: a new project's repository made private on the user's GitHub,
    with the name they picked in a question card, and its work pushed as its `main`; its later
    runs' work comes as pull requests there. Once per job. Never public: the user makes a
    Repository public on GitHub themselves."""
    job = named_job(args, context, acts=True)
    if isinstance(job, str):
        return job
    name, visibility = text(args, "repo_name"), text(args, "visibility")
    if not flag(args, "confirm") or name is None or visibility != "private":
        return tool_error(
            "Publish only after the user picked the Repository's name in a question card: pass"
            " repo_name, visibility private (never public: the user makes it public on GitHub"
            " themselves) and confirm: true. Never assume the name."
        )
    if not REPOSITORY_NAME.match(name):
        return tool_error(f"{name!r} isn't a name GitHub takes: letters, digits, '.', '-', '_'.")
    if (kept := coding_job_repositories.find(context.database, job.job_id)) is not None:
        return tool_error(
            f"Its work is on GitHub already, in {kept.full_name}: a job is published once."
        )
    if job.place == MAC:
        return tool_error(
            files_computer.coding_said(
                "Atlas can't publish a new project on a Mac: it stays in its folder there (its"
                " card's Open shows it), where the user can publish it with"
                " `gh repo create --private --source . --push`. Tell the user plainly."
            )
        )
    if not job.ended:
        return tool_error("It is still working: publish it once its run has ended.")
    lines = reachable(using(context), "repositories")
    if not lines or not isinstance(context.cloud_computer, CloudComputer):
        return tool_error(
            "GitHub isn't connected, so there's nowhere to publish it. Ask with AskToConnect"
            " (connector github), once; after they connect, confirm with them before publishing."
        )
    line, owner = lines[0], _owner(job, context)
    try:
        receipt = await ask_whole_cloud_computer(
            context,
            lambda computer, _asker: job_driver(computer, job.agent, context).status_if_awake(
                job.job_id, owner
            ),
        )
        work = await job_driver(context.cloud_computer, job.agent, context).work(receipt, owner)
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    if work is None or job.work_branch is None:
        return tool_error("It has made no commits yet, so there's nothing to publish.")
    try:
        identity, full_name = await coding_job_github.made(
            line, name=name, private=visibility == "private", job_id=job.job_id
        )
        tip = await coding_job_github.published_as_new(line, full_name, job.work_branch, work)
    except (NotMade, NotPushed) as refused:
        return tool_error(str(refused))
    except ProviderError as error:
        return tool_error(f"GitHub didn't take it: {error}")
    coding_job_repositories.keep(
        context.database,
        JobRepository(
            job.job_id,
            job.task_id,
            line.connection.id,
            identity,
            full_name,
            coding_job_github.NEW_PROJECT_BRANCH,
            tip,
            False,
            context.clock().timestamp(),
        ),
    )
    coding_jobs.published(context.database, job.job_id, full_name)
    return json.dumps(
        {
            "job_id": job.job_id,
            "repo": full_name,
            "url": f"https://github.com/{full_name}",
            "visibility": visibility,
            "message": f"Published as the {visibility} Repository {full_name}, its work on main."
            " Tell the user its address. Work its later runs do comes as pull requests there.",
        },
        ensure_ascii=False,
    )


def _owner(job: Job, context: ToolContext) -> Asker:
    """The task the job runs as, as the cloud computer knows the job's owner: the one that
    launched it or took it over, whichever later turn of its chat was handed its end."""
    task = tasks.find(context.database, job.runs_as)
    assert task is not None
    folder = task_folders.folder_of(context.database, task.session_id, now=context.clock())
    return Asker(task.session_id, task.trigger, task.id, task.epoch, folder=folder)


def job_driver(computer: CloudComputer, agent: str, context: ToolContext) -> CodingAgentDriver:
    found = driver(agent, computer, secrets_for(agent, context))
    assert found is not None
    return found


async def heard(job: Job, receipt: CodingJobReceipt, context: ToolContext) -> Result:
    """How the receipt says the job stands, kept as the run's own reading; a job done in a picked
    Repository has its work pushed and its pull request opened first (no card: the check was the
    launch). When GitHub or the cloud computer can't take that now, the end isn't kept, so the
    next recovery pass tries again and tells the run."""
    computer = context.cloud_computer
    assert isinstance(computer, CloudComputer)
    agent = job_driver(computer, job.agent, context)
    result = agent.result(receipt)
    if result.ended:
        owner = _owner(job, context)
        try:
            result = await coding_job_github.settle(
                using(context),
                job,
                result,
                lambda: agent.work(receipt, owner),
                lambda: agent.artifacts(receipt, owner),
            )
        except (ProviderError, CloudComputerError):
            return result
    coding_jobs.heard(context.database, job.job_id, result, now=context.clock().timestamp())
    return result
