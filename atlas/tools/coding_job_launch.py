"""`CodingAgent`'s `launch`: a new coding job on the cloud computer, or on the user's Mac
(`coding_on_the_mac`), with the coding agent and place `coding_agent_choice` settles, the
Repository `coding_repositories` sets up, the user's named secrets and the images and files it
hands over (`coding_attachments`). It answers at once; the run is woken when the job ends."""

import hashlib
import json
import re
from typing import cast

from atlas import files_computer
from atlas.coding_agent_kinds import ATLAS, KINDS, MAC, CodingAgentName, model_refused
from atlas.coding_job_results import ASK_THE_USER, SHOW_IT_AND_SUM_UP
from atlas.integrations.cloud_computer import (
    CloudComputer,
    CloudComputerError,
    NoAnswer,
    cloud_computer_configured,
)
from atlas.integrations.cloud_computer_coding import CodingJobReceipt, ModelRelay
from atlas.integrations.coding_agents import Launch, model_relay_address
from atlas.store import coding_job_tokens, coding_jobs
from atlas.store.coding_jobs import Job
from atlas.tools import coding_attachments, coding_on_the_mac
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import (
    STOPPED,
    Stopped,
    ask_cloud_computer,
    saved_secrets,
)
from atlas.tools.coding_agent_choice import Chosen, chosen
from atlas.tools.coding_job_asks import NO_RELAY, heard, job_driver, without_a_model
from atlas.tools.coding_job_views import SHOW_ITS_CARD, follow, launch_message, shown, title_of
from atlas.tools.coding_repositories import NoRepository, repository
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# What a launch tells the coding agent beside the user's task.
_BRIEF = (
    "Atlas, the user's assistant, handed you this coding job. The repository is the folder you"
    " work in, on its Work branch {branch}. Find the cause before you change anything, make the"
    " change the task asks for, run the tests, and commit your work on this branch with clear"
    " messages as you go; don't switch branches or rewrite commits already made. Your coding"
    " skills fit this work: systematic-debugging, test-driven-development, code-review,"
    " simplify-code, spike, fix-ci and fix-merge-conflicts." + SHOW_IT_AND_SUM_UP + ASK_THE_USER
)
# The brief's end for a job in a picked Repository, and for one in a new repository of its own.
_PUSHED = (
    " When you're done, Atlas pushes this branch to GitHub and opens its pull request from your"
    " summary and the files it names, so don't push or open one yourself. Only this branch is"
    " pushed, never rewritten: don't amend or rebase what you committed, and never change"
    " anything under .github/, or nothing is pushed. Your pull request's code runs in the"
    " repository's CI, with its settings, as soon as it opens."
)
_STAYS = (
    " This repository is a new project of its own, not on GitHub: there is nothing to push."
    " Atlas publishes it only when the user asks."
)
# What a launch on a Repository Atlas can't reach adds, once.
_CONNECT = (
    " When GitHub isn't connected, or the user hasn't picked this Repository for Atlas, ask with"
    " AskToConnect (connector github), once for this problem; once they've done it, confirm with"
    " them before launching again."
)
# Where a launch names no one place for its job, or a Project folder for the cloud computer.
_ONE_PLACE = (
    "Give one place for the job: a folder (a Project folder on the user's {computer}), a repo or"
    " new_repo, never two."
)
_NO_PLACE = (
    "Name the `repo` (a Repository the user picked, as owner/name), the `folder` (a Project folder"
    " on the user's {computer}, as projects gives it), or pass new_repo: true for a greenfield"
    " ask."
)
_RUNS_ON_THE_MAC = (
    " is a Project folder on the user's {computer}, so its job runs there: launch again with"
    " where: mac. Nothing started."
)
# A GitHub token's name, which secret_names never hands a job.
_GITHUB_TOKEN = re.compile(r"(?i)(^|_)(GH|GITHUB)(_|$)|GITHUB_PAT|GH_TOKEN")


async def launch(args: JsonObject, context: ToolContext) -> str:
    prompt, repo, new_repo = text(args, "prompt"), text(args, "repo"), flag(args, "new_repo")
    folder = text(args, "folder")
    if prompt is None:
        return tool_error("Give the coding job's `prompt`: the problem, not a guessed fix.")
    if folder is not None and (repo is not None or new_repo):
        return tool_error(_ONE_PLACE.format(computer=files_computer.coding_computer()))
    if repo is None and folder is None and not new_repo:
        return tool_error(_NO_PLACE.format(computer=files_computer.coding_computer()))
    named = coding_attachments.named(args)
    if isinstance(named, str):
        return named
    picked = chosen(args, context)
    if not isinstance(picked, Chosen):
        return picked
    agent, where = picked.agent, picked.where
    if refused := without_a_model(agent, context, "Nothing started.", on_the_mac=where == MAC):
        return refused
    model = text(args, "model")
    if model is not None and (refused := model_refused(agent, model)) is not None:
        return tool_error(refused)
    secrets = _named_secrets(args, agent, context)
    if isinstance(secrets, str):
        return secrets
    if where == MAC:
        return await coding_on_the_mac.launch(args, agent, context, model=model, secrets=secrets)
    if folder is not None:
        return tool_error(
            folder + _RUNS_ON_THE_MAC.format(computer=files_computer.coding_computer())
        )
    task = context.task
    if task is None:
        return tool_error("A coding job needs a task to belong to.")
    if not isinstance(context.cloud_computer, CloudComputer) or not cloud_computer_configured():
        return tool_error(NO_CLOUD_COMPUTER)
    relayed = KINDS[agent].relayed
    relay = await model_relay_address() if relayed else None
    if relayed and relay is None:
        return tool_error(NO_RELAY)
    attachments = await coding_attachments.handed(*named, context)
    if isinstance(attachments, str):
        return attachments
    job_id = "job-" + hashlib.sha256(f"{task.id}\0{context.tool_call_id}".encode()).hexdigest()[:24]
    branch = f"atlas/{job_id}"
    now = context.clock().timestamp()
    title = text(args, "title") or title_of(prompt)
    try:
        place = await repository(
            repo,
            new_repo=new_repo,
            draft=flag(args, "draft"),
            job_id=job_id,
            context=context,
            starting_ref=text(args, "starting_ref"),
        )
    except NoRepository as error:
        return tool_error(f"{error}{_CONNECT}")
    except CloudComputerError as error:
        return tool_error(str(error))
    except Stopped:
        return tool_error(STOPPED)
    relayed = None
    if relay is not None:
        token = coding_job_tokens.mint(context.database, job_id=job_id, task_id=task.id, now=now)
        relayed = ModelRelay(relay, token)
    brief = _BRIEF.format(branch=branch) + (_PUSHED if place.repository else _STAYS)
    launched = Launch(
        job_id,
        place.directory,
        prompt,
        brief,
        branch,
        relayed,
        attachments,
        model=model,
        secrets=secrets or None,
    )
    job = Job(
        job_id,
        task.id,
        agent,
        where,
        place.repository.full_name if place.repository else place.directory,
        title,
        branch,
        now,
        None,
        tool_call_id=context.tool_call_id,
        model=model,
        secret_names=tuple(secrets),
    )
    return await _started(launched, job, place.note, context)


async def _started(launched: Launch, job: Job, note: str, context: ToolContext) -> str:
    """Start the job on the cloud computer and follow it; else why it didn't, its token ended
    when it surely didn't start."""
    now = job.started_at
    try:
        receipt = await _start(launched, job.agent, context)
    except NoAnswer as error:
        follow(job, context)
        return tool_error(
            f"{error} Read the job with get and job_id {job.job_id}; do not launch it again. If it"
            " started, you'll be woken when it ends.",
            uncertain=True,
            job_id=job.job_id,
        )
    except CloudComputerError as error:
        coding_job_tokens.revoke(context.database, job_id=job.job_id, now=now)
        return tool_error(str(error))
    except Stopped:
        # The start may have landed: the job is kept stopped, its token ended and its Stop owed
        # on the cloud computer (`api.coding_job_stops`).
        follow(job, context)
        coding_jobs.stopped(context.database, job.job_id, now=now)
        return tool_error(STOPPED)
    follow(job, context)
    result = await heard(job, receipt, context)
    return json.dumps(
        {
            **shown(job, result),
            "message": launch_message(
                job.title, KINDS[job.agent].name, "on the cloud computer", result
            )
            + SHOW_ITS_CARD
            + note,
        },
        ensure_ascii=False,
    )


async def _start(
    launched: Launch, agent: CodingAgentName, context: ToolContext
) -> CodingJobReceipt:
    async def started() -> CodingJobReceipt:
        return await ask_cloud_computer(
            context,
            lambda computer, asker: job_driver(computer, agent, context).start(launched, asker),
        )

    try:
        return await started()
    except NoAnswer:
        # The start may have been heard: the same job id answers its receipt, never a second job.
        return await started()


def _named_secrets(
    args: JsonObject, agent: CodingAgentName, context: ToolContext
) -> dict[str, str] | str:
    """The user's saved secrets `secret_names` names, by name, for the job's commands (names
    only, never values); else why not. A GitHub token never goes: a job's
    pushes go through the server's rules."""
    given: object = args.get("secret_names") or []
    listed = cast(list[object], given) if isinstance(given, list) else None
    if listed is None or not all(isinstance(each, str) for each in listed):
        return tool_error("Give `secret_names` as a list of the names of the user's saved secrets.")
    names = list(dict.fromkeys(str(each) for each in listed))
    if not names:
        return {}
    if agent != ATLAS:
        return tool_error(
            f"{KINDS[agent].name} gets only its own key; secret_names go to Atlas's coding agent's"
            " jobs."
        )
    if github := [name for name in names if _GITHUB_TOKEN.search(name)]:
        return tool_error(
            f"{', '.join(github)} looks like a GitHub token, which a coding job never gets: its"
            " work reaches GitHub through Atlas."
        )
    saved = saved_secrets(context)
    if missing := [name for name in names if name not in saved]:
        return tool_error(
            f"The user has no saved secret named {', '.join(missing)}. Ask for it with"
            " RequestSecret, never in the chat, then launch again."
        )
    return {name: saved[name] for name in names}
