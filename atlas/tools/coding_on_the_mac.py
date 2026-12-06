"""A coding job on the user's Mac (`CodingAgent` with where mac): any of the three coding agents,
run there by the desktop app as one long-running job in an Atlas folder of its own
(`~/Atlas/coding-jobs/<job id>`), never in the user's own checkout: a picked Repository cloned
there, or a side copy of one of the user's Project folders (`folder`, or a `repo` the user never
picked whose origin a Project folder names), either from the launch's `starting_ref` when it names
one, the branch it ends on (its Work branch unless it made another) pushed with the user's own
sign-in on the Mac, its pull request opened with
their `gh` when that is signed in
(docs/adr/2026-11-07-a-coding-job-on-the-mac-is-approved-once.md,
docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md). The job
is approved once when
it starts, by that computer's Execution setting: Never allow refuses it, Ask every time puts the
whole job on one card, and Always allow lets Auto Review check it as it runs
(`auto_review_gate`). The Mac tells the engine when it ends (`api.mac_coding_jobs`), which wakes
the run as for the cloud computer; a follow-up, a read of how it stands (`get`), a dump, a
cancel and a delete (its folder removed there) go to the Mac it runs on. A
Mac asleep or with Atlas closed, and a Windows computer, fail the launch saying so and offering the
cloud computer when the profile has one. Images and files go with the start or follow-up
(`coding_attachments.for_the_mac`) into the job's repository there, and the desktop gives the
coding agent Atlas's coding skills in the job's folder, which the brief names as on the cloud
computer."""

import hashlib
import json
from dataclasses import dataclass
from typing import cast

from atlas import config, files_computer, model_relay_route
from atlas.coding_agent_kinds import ATLAS, KINDS, MAC, TAKES_CODING_JOBS, CodingAgentName, NoModel
from atlas.coding_job_results import ASK_THE_USER, ENDED, SHOW_IT_AND_SUM_UP, from_the_mac
from atlas.connections import coding_job_github
from atlas.connections.coding_job_github import NotPicked
from atlas.connections.reach import NotConnected
from atlas.devices.devices import Answered, Devices, OnTheLine
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.integrations.coding_agents import model_relay_address
from atlas.model_providers import ModelWire
from atlas.store import coding_job_tokens, coding_jobs, mac_execution
from atlas.store.coding_jobs import Job
from atlas.tools import coding_attachments
from atlas.tools.arguments import flag, text
from atlas.tools.cloud_computer_asks import saved_secrets
from atlas.tools.coding_job_views import (
    LONGEST_JOB,
    READ_ALLOWANCE,
    SHOW_ITS_CARD,
    follow,
    launch_message,
    reply_mode,
    shown,
    title_of,
)
from atlas.tools.computer_commands import COMMANDS, chosen_computer
from atlas.tools.connected import using
from atlas.tools.mac_shell import ASKED_IN_A_CHAT, NEVER_ALLOWED
from atlas.tools.on_the_mac import ask_mac, on_mac
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

CODING_AGENT = "CodingAgent"
# How long the Mac has to take a start, a follow-up or a stop: the clone and the coding agent run
# after it answers.
_ANSWER_S = 60
# How long the Mac has to say how a job stands: its counts are git's read of the job's folder.
_STATUS_S = 30
# How long the Mac has to say which Project folders it has: a walk of the home folder.
_PROJECTS_S = 30
# How long the Mac has to remove a job's folder: its repository's dependencies and builds with it.
_REMOVE_S = 120
_OFFER = " Offer to run it on the cloud computer instead (launch again with where: cloud_computer)."
# What a job of the user's own coding agent that a Mac couldn't start offers with no cloud computer.
_ATLAS_INSTEAD = " Offer Atlas's coding agent instead (launch again with agent atlas)."
# What a computer that takes no coding job is, as a refused job names it.
_NOT_A_MAC = {"windows": "a Windows PC"}
_ONLY_A_MAC = (
    "Coding jobs run only on a Mac or a Linux computer, and the user's computer with Commands on"
    " is {computer}, so nothing started."
)
# The coding skills a coding job is given wherever it runs (cloud_computer/coding_agent/skills/,
# which the desktop app carries too), named in its brief.
_SKILLS = (
    " Your coding skills fit this work: systematic-debugging, test-driven-development,"
    " code-review, simplify-code, spike, fix-ci and fix-merge-conflicts."
)
# How a job on a Mac takes its screenshots: Chrome's own sandbox can't start inside the job's box
# (desktop/src/main/coding-jobs/box.ts), and Docker and other daemons are refused there.
_BROWSER = (
    " Take screenshots with headless Chrome or Chromium started with --no-sandbox (Playwright"
    " does this itself); Chrome's own sandbox can't start inside this job's."
)
# How a job on Linux takes its screenshots and reaches a local service: its box fails every local
# socket (desktop/src/main/coding-jobs/socket-filter.ts), which full Chrome needs to start and
# Playwright's headless shell doesn't.
_BROWSER_ON_LINUX = (
    " Take screenshots with Playwright's own headless browser (its default headless Chromium, not"
    " channel chrome): full Chrome can't start inside this job's box. Local sockets can't be opened"
    " here, so a test that reaches a local service, a database among them, does so over TCP on"
    " localhost."
)
# What a job on a Mac is told beside the user's task, as facts: the same work as on the cloud
# computer, kept in its own folder, git's settings kept in a file of its own, and which branch
# Atlas pushes, which no rule of git binds
# (docs/adr/2026-12-03-a-coding-job-on-the-mac-works-in-a-side-copy-of-a-project-folder.md).
_BRIEF = (
    "Atlas, the user's assistant, handed you this coding job on a {computer}. The repository is"
    " the folder you work in, {what}, on its Work branch {branch}. A write anywhere else is refused"
    " but in its temporary folders and build caches, the user's own copies of their repositories"
    " included. Find the cause before you change anything, make the change the task asks for, run"
    " the tests, and commit your work with clear messages as you go. git config keeps its"
    " settings in a file of this job's own and reads only that file (git remote -v names the"
    " remotes)." + _SKILLS + SHOW_IT_AND_SUM_UP + "{browser}" + ASK_THE_USER
)
# How the branch goes, whichever it is: over Atlas's own push of it, else only made or moved on.
_HOW_IT_GOES = (
    " A branch Atlas pushed before goes as it stands, amended or rebased commits included, unless"
    " someone else pushed to it since; a branch Atlas never pushed goes when it adds to what the"
    " remote has. The remote's default branch and the branch the pull request goes into take"
    " the work only through that pull request, so a job that ends on one has nothing pushed."
)
_PUSHED = (
    " When you're done, Atlas pushes the branch the repository is on, this Work branch or another"
    " you made, with the user's own GitHub sign-in, and opens its pull request from your summary;"
    " you have no GitHub sign-in here." + _HOW_IT_GOES
)
_STAYS = " This repository is new and stays in its folder; there is nothing to push."
# A Project folder's job: its branch ends in the user's project, whose git data the side copy
# shares with the user's own checkout.
_IN_THE_PROJECT = (
    " When you're done, the branch is in the user's project, and Atlas pushes the branch the side"
    " copy is on, this Work branch or another you made, with the user's own sign-in when the"
    " project has a remote, opening its pull request from your summary when that is on GitHub;"
    " you have no sign-in here."
    + _HOW_IT_GOES
    + " The project's git data is shared with the user's own checkout: any git command works here"
    " (stash, tag, other branches, rebase{gc}), and the branches, tags and stashes you see are the"
    " user's too. A branch the user or another job has checked out can't move. The project's own"
    " settings, hooks and info/ stay the user's, so git remote add fails and git branch -m renames"
    " the branch but reports an error; git checkout -b makes a new branch cleanly.{linux}"
)
# Where a job's full transcript was written, and how it is read.
_DUMPED = (
    "Written on the user's {computer}, in the job's folder: read it with Read and the {computer}'s"
    " machineId (JSONL, the coding agent's own events, one a line; its final report is near the"
    " end). A command on it is refused, as anything in the job's folder."
)
# What git can't do in a Linux box, where the project's packed-refs file can't be rewritten.
_ON_LINUX = (
    " On this Linux computer, deleting a branch or tag, git pack-refs and git gc fail: the"
    " project's packed refs can't be rewritten here. The user's own checkout shows only its git"
    " data here, so git status there lists its files as deleted though they're untouched: run git"
    " in this folder, never in theirs."
)


async def launch(
    args: JsonObject,
    agent: CodingAgentName,
    context: ToolContext,
    *,
    model: str | None = None,
    secrets: dict[str, str] | None = None,
) -> str:
    """Start the job on the user's Mac once its Execution setting lets it: the card first under
    Ask every time, nothing under Never allow. The user's own coding agent runs on `model` when
    they named one; Atlas's coding agent gets the user's named `secrets` in its environment
    there."""
    task = context.task
    if task is None:
        return tool_error("A coding job needs a task to belong to.")
    computer = _computer(args, context)
    if isinstance(computer, str):
        return computer
    if (held := _held(computer, context)) is not None:
        return held
    attachments = await _attachments(args, context)
    if isinstance(attachments, str):
        return attachments
    try:
        place = await _where_it_works(args, context, computer)
    except (NotPicked, NotConnected, NotOnTheMac) as error:
        return tool_error(str(error))
    if context.reviewed_card_id is None and _mode(computer, context) == "ask":
        if context.prepare_review is None:
            return tool_error(ASKED_IN_A_CHAT.format(mac=computer.name) + _offer())
        named = {**args, "where": "mac", "device_id": computer.device_id}
        if isinstance(place, InAFolder):
            named = {**{k: v for k, v in named.items() if k != "repo"}, "folder": place.path}
        return await context.prepare_review(CODING_AGENT, named, context)
    job_id = "job-" + hashlib.sha256(f"{task.id}\0{context.tool_call_id}".encode()).hexdigest()[:24]
    branch = f"atlas/{job_id}"
    now = context.clock().timestamp()
    relay = await _relay(agent, job_id, task.id, context, now)
    prompt = text(args, "prompt") or ""
    title = text(args, "title") or title_of(prompt)
    sent, kept_as, folder = _placed(place, args, job_id)
    params: JsonObject = {
        "job_id": job_id,
        "agent": agent,
        **sent,
        "work_branch": branch,
        "title": title,
        "prompt": prompt,
        "brief": _brief(branch, place, computer.platform),
        "draft": flag(args, "draft"),
        "relay": relay,
        "attachments": attachments,
        "model": model,
        "secrets": secrets or {},
    }
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.start",
        params,
        within_s=_ANSWER_S,
        device_id=computer.device_id,
        changes=True,
    )
    job = Job(
        job_id,
        task.id,
        agent,
        MAC,
        kept_as,
        title,
        branch,
        now,
        None,
        tool_call_id=context.tool_call_id,
        device_id=computer.device_id,
        model=model,
        secret_names=tuple(secrets or {}),
        folder=folder,
        platform=computer.platform,
    )
    if isinstance(answered, str):
        return _not_started(answered, job, context)
    follow(job, context)
    result = from_the_mac(agent, answered.result, cloud_computer=cloud_computer_configured())
    coding_jobs.heard(context.database, job_id, result, now=now)
    return json.dumps(
        {
            **on_mac(answered),
            **shown(job, result),
            "message": launch_message(
                title,
                KINDS[agent].name,
                f"on {answered.device_name}, in its own folder there",
                result,
            )
            + SHOW_ITS_CARD,
        },
        ensure_ascii=False,
    )


@dataclass(frozen=True)
class InAFolder:
    """A Project folder on the user's Mac a job works in a side copy of, by its path from the
    home folder (`~/code/billing`)."""

    path: str

    @property
    def name(self) -> str:
        """The project's name, its folder's, as the user calls it."""
        return self.path.rstrip("/").rsplit("/", 1)[-1]


class NotOnTheMac(LookupError):
    """The Repository named is neither picked nor the origin of one Project folder on the Mac."""


async def _where_it_works(
    args: JsonObject, context: ToolContext, computer: OnTheLine
) -> str | InAFolder | None:
    """Where the job works: the Project folder `folder` names; a picked Repository, cloned as
    before (as GitHub names it); else the Project folder on the Mac whose origin is the `repo`
    named; None for a new project. Raises `NotOnTheMac` when no one folder there is it, and
    `NotPicked` or `NotConnected` when GitHub refused the Repository for another reason."""
    folder, repo = text(args, "folder"), text(args, "repo")
    if folder is not None:
        return InAFolder(folder)
    if repo is None or flag(args, "new_repo"):
        return None
    try:
        return (await coding_job_github.picked(using(context), repo)).full_name
    except (NotPicked, NotConnected):
        mine = await _project_folders_of(repo, context, computer)
    if len(mine) == 1:
        return InAFolder(mine[0])
    if not mine:
        raise NotOnTheMac(
            f"{repo} isn't on {computer.name}: no Project folder there has it as its origin"
            " (projects lists them), and it isn't a Repository the user picked for Atlas, so"
            " nothing started."
        )
    raise NotOnTheMac(
        f"Several Project folders on {computer.name} have {repo} as their origin:"
        f" {', '.join(mine)}. Ask the user which one in a question card, then launch with its path"
        " as folder. Nothing started."
    )


async def _project_folders_of(repo: str, context: ToolContext, computer: OnTheLine) -> list[str]:
    """The paths of the Project folders on the Mac whose origin is the GitHub repository `repo`;
    none when the Mac couldn't say."""
    answered = await asked_projects(context, computer)
    if isinstance(answered, str):
        return []
    folders = cast(list[JsonObject], answered.result["folders"])
    return [
        str(each["path"])
        for each in folders
        if str(cast(JsonObject, each["origin"]).get("repo", "")).lower() == repo.lower()
    ]


async def asked_projects(context: ToolContext, computer: OnTheLine) -> Answered | str:
    """The Mac's answer to `coding.projects` (`CodingProjectsResult`), a read; else why not."""
    return await ask_mac(
        context,
        COMMANDS,
        "coding.projects",
        {},
        within_s=_PROJECTS_S,
        device_id=computer.device_id,
        changes=False,
    )


def _placed(
    place: str | InAFolder | None, args: JsonObject, job_id: str
) -> tuple[JsonObject, str, str | None]:
    """Where the job works as `coding.start` says it, as the job's `repo` keeps it (its Repository,
    a Project folder's name, or a new project's folder, beside the job's record and transcript)
    and its Project folder. A Repository's clone or a Project folder's side copy starts from the
    launch's `starting_ref`; a new project has none to start from."""
    ref = text(args, "starting_ref")
    if isinstance(place, InAFolder):
        sent: JsonObject = {"repo": None, "folder": place.path, "starting_ref": ref}
        return sent, place.name, place.path
    sent = {"repo": place, "folder": None, "starting_ref": ref if place else None}
    return sent, place or f"~/Atlas/coding-jobs/{job_id}/repo", None


def _brief(branch: str, place: str | InAFolder | None, platform: str) -> str:
    """What the job is told beside the user's task, by where it works and the platform of the
    computer it runs on."""
    linux = platform == "linux"
    computer = files_computer.coding_computer(platform)
    browser = _BROWSER_ON_LINUX if linux else _BROWSER
    if isinstance(place, InAFolder):
        what = (
            f"a side copy (a git worktree) of the user's project {place.name}, in a folder of"
            " Atlas's own; the user's own checkout of it stays as it is"
        )
        in_the_project = _IN_THE_PROJECT.format(
            gc="" if linux else ", gc", linux=_ON_LINUX if linux else ""
        )
        told = _BRIEF.format(computer=computer, what=what, branch=branch, browser=browser)
        return told + in_the_project
    what = "a folder of Atlas's own"
    brief = _BRIEF.format(computer=computer, what=what, branch=branch, browser=browser)
    return brief + (_PUSHED if place else _STAYS)


def _not_started(answered: str, job: Job, context: ToolContext) -> str:
    """Why the Mac didn't take the start, offering what else the user has (`_offer`; nothing for a
    Project folder's job, which only the Mac reaches). When it may have started, its end is taken
    when the Mac tells it, or, when the user's Stop cut the ask short, its token ends and its Stop
    is owed there; otherwise its token ends now."""
    now = job.started_at
    refused = json.loads(answered)
    if refused.get("uncertain"):
        follow(job, context)
        if context.stopped is not None and context.stopped.is_set():
            coding_jobs.stopped(context.database, job.job_id, now=now)
    else:
        coding_job_tokens.revoke(context.database, job_id=job.job_id, now=now)
    offer = "" if job.folder is not None else _offer(job.agent)
    return json.dumps({**refused, "error": refused["error"] + offer}, ensure_ascii=False)


async def get(job: Job, context: ToolContext) -> str:
    """How the job stands: while it works, its Mac's read of it now (its change counts and the
    screenshots and recordings saved so far, as the cloud computer's status gives); once it ended,
    or when its Mac can't say, what the Mac last told."""
    last: JsonObject = {**shown(job, job.result), "where": "mac"}
    if job.result is not None and job.result.ended:
        return json.dumps(last, ensure_ascii=False)
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.status",
        {"job_id": job.job_id},
        within_s=_STATUS_S,
        device_id=job.device_id,
        changes=False,
    )
    if isinstance(answered, str):
        why = json.loads(answered).get("error", "")
        note = (
            f"The user's {files_computer.coding_computer()} couldn't say how far it got now"
            f" ({why}); this is what it last said."
        )
        return json.dumps({**last, "note": note}, ensure_ascii=False)
    result = from_the_mac(job.agent, answered.result, cloud_computer=cloud_computer_configured())
    coding_jobs.heard(context.database, job.job_id, result, now=context.clock().timestamp())
    said = answered.result
    return json.dumps(
        {
            **on_mac(answered),
            **shown(job, result),
            "where": "mac",
            "changes": said.get("changes"),
            "artifacts": said.get("artifacts") or [],
        },
        ensure_ascii=False,
    )


async def reply(job: Job, args: JsonObject, context: ToolContext) -> str:
    """Send the job more work on its Mac; a job whose turn ended starts again and is the replying
    task's from then on, so that run is woken when it ends."""
    task = context.task
    if task is None:
        return tool_error("A follow-up needs a task to belong to.")
    computer = _computer({"device_id": job.device_id}, context)
    if isinstance(computer, str):
        return computer
    held = _held(computer, context)
    if held is not None:
        return held
    attachments = await _attachments(args, context)
    if isinstance(attachments, str):
        return attachments
    now = context.clock().timestamp()
    relay = await _relay(job.agent, job.job_id, task.id, context, now)
    saved = saved_secrets(context) if job.secret_names else {}
    params: JsonObject = {
        "job_id": job.job_id,
        "prompt": text(args, "prompt") or "",
        "mode": reply_mode(args) or "queue",
        "relay": relay,
        "attachments": attachments,
        "secrets": {name: saved[name] for name in job.secret_names if name in saved},
    }
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.reply",
        params,
        within_s=_ANSWER_S,
        device_id=computer.device_id,
        changes=True,
    )
    if isinstance(answered, str):
        if relay is not None:
            coding_job_tokens.revoke_one(context.database, str(relay["token"]), now=now)
        return answered
    if job.result is not None or job.state in ENDED or answered.result.get("restarted"):
        coding_jobs.followed_up(
            context.database,
            job.job_id,
            task_id=task.id,
            give_up_at=now + LONGEST_JOB + READ_ALLOWANCE,
        )
    again = coding_jobs.find(context.database, job.job_id)
    assert again is not None
    return json.dumps(
        {
            **on_mac(answered),
            **shown(again, None),
            "message": f"Sent the follow-up to the coding job “{again.title}” on"
            f" {answered.device_name}. It carries on on its own branch: you're woken with its"
            " result when it ends, so don't poll it with get. Tell the user what you sent.",
        },
        ensure_ascii=False,
    )


async def cancel(job: Job, context: ToolContext) -> str:
    """End the job on its Mac: its coding agent's whole process group is killed there."""
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.stop",
        {"job_id": job.job_id},
        within_s=_ANSWER_S,
        device_id=job.device_id,
        changes=True,
    )
    if isinstance(answered, str):
        return answered
    result = from_the_mac(job.agent, answered.result, cloud_computer=cloud_computer_configured())
    coding_jobs.heard(context.database, job.job_id, result, now=context.clock().timestamp())
    return json.dumps({**on_mac(answered), **shown(job, result)}, ensure_ascii=False)


async def dump(job: Job, context: ToolContext) -> str:
    """The job's full transcript in a file in its folder on the Mac, written now."""
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.dump",
        {"job_id": job.job_id},
        within_s=_ANSWER_S,
        device_id=job.device_id,
    )
    if isinstance(answered, str):
        return answered
    return json.dumps(
        {
            **on_mac(answered),
            "job_id": job.job_id,
            "path": answered.result["path"],
            "bytes": answered.result["bytes"],
            "message": _DUMPED.format(computer=files_computer.coding_computer()),
        },
        ensure_ascii=False,
    )


async def remove(job: Job, context: ToolContext) -> str | None:
    """Remove the job's folder on its Mac (`coding.remove`): its record and its repository, or
    its side copy of a Project folder, whose git is told it is gone; its Work branch stays in the
    project. Why nothing was deleted, else None."""
    answered = await ask_mac(
        context,
        COMMANDS,
        "coding.remove",
        {"job_id": job.job_id},
        within_s=_REMOVE_S,
        device_id=job.device_id,
    )
    if not isinstance(answered, str):
        return None
    said = cast(JsonObject, json.loads(answered))
    said["error"] = (
        "Nothing was deleted: the job's folder is on the user's"
        f" {files_computer.coding_computer()}, which didn't remove it. {said['error']} Try again"
        " once it can."
    )
    return json.dumps(said, ensure_ascii=False)


def the_mac(args: JsonObject, context: ToolContext, *, not_a_mac: str) -> OnTheLine | str:
    """The Mac or Linux computer with Commands on that coding work goes to: the one its card was
    decided for or the call names, else the one the user used last of those that take a coding
    job (`computer_commands.chosen_computer`); else why there is none, in plain words, and
    `not_a_mac` (naming the {computer}) for a computer that takes none."""
    devices = context.devices
    if not isinstance(devices, Devices):
        return "This Atlas can't reach the user's computers."
    named = context.reviewed_device_id or text(args, "device_id")
    picked = chosen_computer(args, context, preferring=TAKES_CODING_JOBS)
    chosen = next((d for d in devices.switched_on(COMMANDS) if d.device_id == picked), None)
    if chosen is None:
        return devices.unreachable(COMMANDS, named)
    if chosen.platform not in TAKES_CODING_JOBS:
        return not_a_mac.format(computer=_NOT_A_MAC.get(chosen.platform, "another computer"))
    return chosen


def _offer(agent: CodingAgentName = ATLAS) -> str:
    """What a job a Mac didn't take offers instead: the cloud computer when the profile has one,
    and Atlas's coding agent in place of the user's own; nothing when there is neither."""
    if cloud_computer_configured():
        return _OFFER if agent == ATLAS else _OFFER[:-1] + " or Atlas's coding agent."
    return "" if agent == ATLAS else _ATLAS_INSTEAD


def _computer(args: JsonObject, context: ToolContext) -> OnTheLine | str:
    """The Mac the job goes to (`the_mac`), or why there is none, offering the cloud computer when
    the profile has one."""
    chosen = the_mac(args, context, not_a_mac=_ONLY_A_MAC)
    return tool_error(chosen + _offer()) if isinstance(chosen, str) else chosen


async def _attachments(args: JsonObject, context: ToolContext) -> list[JsonObject] | str:
    """The call's images and files, read and checked to go with it to the Mac."""
    named = coding_attachments.named(args)
    if isinstance(named, str):
        return named
    return await coding_attachments.for_the_mac(*named, context)


def _mode(computer: OnTheLine, context: ToolContext) -> str:
    return mac_execution.mode(context.database, computer.device_id)


def _held(computer: OnTheLine, context: ToolContext) -> str | None:
    """Why the computer's Execution setting refuses the job: Never allow holds even for a card
    decided earlier."""
    if _mode(computer, context) == "never":
        return tool_error(NEVER_ALLOWED.format(mac=computer.name) + _offer())
    return None


async def _relay(
    agent: CodingAgentName, job_id: str, task_id: str, context: ToolContext, now: float
) -> JsonObject | None:
    """The model relay with a fresh token, for Atlas's coding agent only: at its public address,
    else at its path alone, which the Mac reads against the engine's address it reaches; and the
    API its calls go through, the one the user's model speaks (`ToolContext.coding_wire`)."""
    if not KINDS[agent].relayed:
        return None
    address = await model_relay_address() or model_relay_route.path(config.profile_name())
    token = coding_job_tokens.mint(context.database, job_id=job_id, task_id=task_id, now=now)
    wire = context.coding_wire(True) if context.coding_wire is not None else "responses"
    sent: ModelWire = "responses" if isinstance(wire, NoModel) else wire
    return {"base_url": address, "token": token, "wire": sent}
