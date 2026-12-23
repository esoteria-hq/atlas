"""`CodingAgent`, a coding job: Atlas hands work in a
repository to a coding agent (Atlas's coding agent, or the user's Claude Code or Codex; which one
and where is `coding_agent_choice`, the drivers `integrations.coding_agents`, the Codex sign-in
`coding_agent_sign_in`) and keeps talking to the user. This module is the tool: its actions, what
the model is told of each, and its card. The user's own Claude Code and Codex are offered only while
config.yaml switches each on (`_schema`, built when a session pins its tools).
`launch` (`coding_job_launch`) answers at once; the run waits on the job as on a background command
(`store.coding_jobs`, read by `api.coding_job_notices`) and is woken with how it ended in its Task
note (`harness.coding_job_news`). `list` answers the jobs this chat launched (in a routine's run,
every run of the routine; `coding_job_reads`), `get` one job's state, `dump` writes its full
transcript to a file where it runs, `reply` sends it more work (the replying run then waits
on it as after a launch, taking over an ended job an earlier task launched), `cancel` ends one
(`coding_job_asks`); a launch and a reply hand over images and files, a file the user sent in the
chat copied where the job runs first (`coding_attachments`). Only the main agent has it: chat,
a routine's run, a Wake-up and the Coordinator (`toolsets`); no Subagent type does
(`subagent_types`). A launch and a reply are Auto Reviewed as they run, more strictly when nobody
asked for the work."""

import inspect
import json
import sqlite3
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal, cast

from pydantic import BaseModel, Field

from atlas import coding_agent_kinds as kinds
from atlas import config, files_computer
from atlas.coding_agent_kinds import AcpHarness, Place, UsersAgent
from atlas.config_coding_agents import (
    agent_display_name,
    configured_acp_harnesses,
    find_code_harness_binary,
    users_coding_agents_on,
)
from atlas.connections import file_sources
from atlas.integrations.cloud_computer_config import cloud_computer_configured
from atlas.store import coding_agent_choices, model_keys
from atlas.store import subscription_waterfall as waterfall_store
from atlas.store.model_keys import SubscriptionName
from atlas.tools import (
    coding_attachments,
    coding_job_asks,
    coding_job_launch,
    coding_job_reads,
    coding_job_upkeep,
    coding_job_views,
    coding_on_the_mac,
    file_shape,
)
from atlas.tools.action_cards import ActionCard, Call, Line
from atlas.tools.arguments import flag, text
from atlas.tools.coding_agent_choice import choose
from atlas.tools.coding_agent_sign_in import sign_in
from atlas.tools.computer_cards import APP
from atlas.tools.registry import (
    AsItRuns,
    Effects,
    InARun,
    JsonObject,
    ToolContext,
    parameters_from_model,
    register,
)
from atlas.tools.tool_outcome import tool_error

_SUB_AGENTS: dict[SubscriptionName, tuple[UsersAgent, str, str]] = {
    "claude": ("claude_code", "claude", "Claude"),
    "chatgpt": ("codex", "codex", "ChatGPT"),
}
_CFG_SUBS: dict[str, SubscriptionName] = {
    "claude-subscription": "claude",
    "chatgpt-subscription": "chatgpt",
}


def _local_subs(
    database: sqlite3.Connection, *, unswitched_only: bool = False
) -> tuple[tuple[UsersAgent, str], ...]:
    saved = model_keys.subscription(database)
    primary = _CFG_SUBS.get(str(config.setting("model"))) or (saved.name if saved else None)
    if primary is None:
        return ()
    backup = waterfall_store.backup(database)
    subs = (primary, backup.name) if backup and backup.name != primary else (primary,)
    on = set(users_coding_agents_on()) if unswitched_only else set[UsersAgent]()
    return tuple(
        (agent, label)
        for sub in subs
        for agent, cmd, label in (_SUB_AGENTS[sub],)
        if agent not in on and find_code_harness_binary(cmd) is not None
    )


def _local_override_agents(database: sqlite3.Connection) -> tuple[UsersAgent, ...]:
    return tuple(agent for agent, _ in _local_subs(database, unswitched_only=True))


def _pick_local_agent(
    args: JsonObject, context: ToolContext, named_where: Place | None
) -> UsersAgent | None:
    if not (available := _local_override_agents(context.database)):
        return None
    if (requested := text(args, "agent")) is not None:
        return requested if requested in available else None
    default = coding_agent_choices.read(context.database).default
    if default in available:
        return default
    targets_mac = named_where == kinds.MAC or not cloud_computer_configured()
    no_model = coding_job_asks.without_a_model(kinds.ATLAS, context, "Nothing started.")
    return available[0] if default == kinds.ATLAS and targets_mac and no_model is not None else None


def _local_launch_error(args: JsonObject, agent: UsersAgent) -> str | None:
    prompt, repo, new_repo = text(args, "prompt"), text(args, "repo"), flag(args, "new_repo")
    folder, computer = text(args, "folder"), files_computer.coding_computer()
    error: str | None = None
    if prompt is None:
        error = "Give the coding job's `prompt`: the problem, not a guessed fix."
    elif folder is not None and (repo is not None or new_repo):
        error = f"Give one place for the job: folder, repo or new_repo on {computer}."
    elif repo is None and folder is None and not new_repo:
        error = f"Name `repo`, `folder` on the user's {computer}, or `new_repo: true`."
    elif isinstance(named := coding_attachments.named(args), str):
        return named
    elif (model := text(args, "model")) is not None and (bad := kinds.model_refused(agent, model)):
        error = bad
    else:
        raw_secrets: object = args.get("secret_names") or []
        listed = cast(list[object], raw_secrets) if isinstance(raw_secrets, list) else None
        if listed is None or not all(isinstance(x, str) for x in listed):
            error = "Give `secret_names` as a list of the names of the user's saved secrets."
        elif listed:
            error = f"{agent_display_name(agent)} does not accept `secret_names`."
    return tool_error(error) if error is not None else None


async def _launch(args: JsonObject, context: ToolContext) -> str:
    raw_where, named_where = text(args, "where"), kinds.place(text(args, "where"))
    if (raw_where is not None and named_where is None) or named_where == kinds.CLOUD_COMPUTER:
        return await coding_job_launch.launch(args, context)
    if (local_agent := _pick_local_agent(args, context, named_where)) is not None:
        if (err := _local_launch_error(args, local_agent)) is not None:
            return err
        if named_where == kinds.MAC:
            now = context.clock().timestamp()
            coding_agent_choices.remember_place(context.database, local_agent, kinds.MAC, now=now)
        return await coding_on_the_mac.launch(
            args, local_agent, context, model=text(args, "model"), secrets={}
        )
    answered = await coding_job_launch.launch(args, context)
    local_subs = _local_subs(context.database)
    targets_mac = named_where == kinds.MAC or not cloud_computer_configured()
    no_model = coding_job_asks.without_a_model(kinds.ATLAS, context, "Nothing started.")
    if local_subs and targets_mac and text(args, "agent") == kinds.ATLAS and no_model is not None:
        payload = cast(JsonObject, json.loads(answered))
        if isinstance(payload.get("error"), str):
            agent, label = local_subs[0]
            comp = files_computer.coding_computer()
            payload["error"] = (
                f"{payload['error']} On this {comp}, launch with agent: {agent}"
                f" to run with your connected {label} subscription."
            )
            return json.dumps(payload, ensure_ascii=False)
    return answered


async def _reply(args: JsonObject, context: ToolContext) -> str:
    job = coding_job_views.named(args, context, acts=True)
    local = _local_override_agents(context.database)
    if isinstance(job, str) or job.place != kinds.MAC or job.agent not in local:
        return await coding_job_asks.reply(args, context)
    if text(args, "prompt") is None:
        return tool_error("Give the follow-up's `prompt`: the more work, in full.")
    if coding_job_views.reply_mode(args) is None:
        return tool_error("`mode` is queue, steer or interrupt.")
    return await coding_on_the_mac.reply(job, args, context)


def _models(args: JsonObject, context: ToolContext) -> str:
    if (req := text(args, "agent")) is None or req not in _local_override_agents(context.database):
        return coding_job_reads.models(args, context)
    kind = kinds.KINDS[req]
    return json.dumps(
        {"agent": kind.name, "models": list(kind.models or ()), "message": kind.models_said},
        ensure_ascii=False,
    )


def _choose(args: JsonObject, context: ToolContext) -> str:
    local = _local_override_agents(context.database)
    if (named := text(args, "agent")) is None or named not in local:
        return choose(args, context)
    raw_where, default = text(args, "where"), flag(args, "default")
    runs = kinds.place(raw_where)
    if runs == kinds.CLOUD_COMPUTER or not (default or runs):
        return choose(args, context)
    if raw_where is not None and runs is None:
        return tool_error("`where` is cloud_computer or mac, for a non-Atlas coding agent.")
    now = context.clock().timestamp()
    if default:
        coding_agent_choices.make_default(context.database, named, now=now)
    coding_agent_choices.remember_place(context.database, named, kinds.MAC, now=now)
    effective = named if default else coding_agent_choices.read(context.database).default
    said = (
        f"{agent_display_name(effective)} does every coding job that names no coding agent;"
        f" {agent_display_name(named)} runs on their {files_computer.coding_computer()}."
    )
    return json.dumps({"default": effective, "message": said}, ensure_ascii=False)


async def coding_agent(args: JsonObject, context: ToolContext) -> str:
    action = _ACTIONS.get(text(args, "action") or "")
    if action is None:
        return tool_error(f"Give the `action`: {', '.join(_ACTIONS)}.")
    answered = action.run(args, context)
    return await answered if inspect.isawaitable(answered) else answered


class CodingAttachmentUrlItem(BaseModel):
    url: str


class CodingAttachmentFileParams(BaseModel):
    message_file_id: str | None = Field(
        default=None,
        description=str(file_sources.SHAPE["properties"]["message_file_id"]["description"]),
    )
    published_id: str | None = Field(
        default=None,
        description=str(file_sources.SHAPE["properties"]["published_id"]["description"]),
    )
    path: str | None = Field(
        default=None,
        description=str(file_sources.SHAPE["properties"]["path"]["description"]),
    )


type CodingAttachment = str | CodingAttachmentUrlItem | CodingAttachmentFileParams


type Own = tuple[UsersAgent, ...]


@dataclass(frozen=True)
class Action:
    """One of `CodingAgent`'s actions: what runs it, what the model is
    told it does (by the user's own coding agents switched on), whether Auto Review checks it as
    it runs (a launch and a follow-up alone; every other action reads, or changes only how Atlas
    keeps a job), and the user's own coding agents it is only for (offered while one is on)."""

    run: Callable[[JsonObject, ToolContext], Awaitable[str] | str]
    said: str | Callable[[Own, tuple[AcpHarness, ...]], str]
    reviewed: bool = False
    only_for: Own = ()


def _launch_said(own: Own, acp: tuple[AcpHarness, ...] = ()) -> str:
    extra = [
        kinds.KINDS[kinds.ATLAS].name,
        *(each.name for each in acp),
        *(kinds.KINDS[agent].name for agent in own),
    ]
    uses = " or ".join(f'"use {name}"' for name in extra)
    their_own = (
        " With no agent, the user's default coding agent does the job (Pi unless they chose"
        " another in Settings or with choose); name agent only when the user does"
        f" ({uses} is that job's alone): the job sets the coding agent up itself, so never"
        " look for it or run it yourself first. Where a non-default coding agent runs is asked"
        " once in the chat (or set in Settings) and remembered: pass where only when the user"
        " says where."
    )
    model = " Pass model only when the user explicitly asked for one (models lists them)."
    yours = files_computer.coding_word()
    return _LAUNCH.format(
        model=model,
        their_own=their_own,
        computer=files_computer.coding_computer(),
        yours=yours,
        local="Xcode, the user's local setup" if yours == "Mac" else "the user's local setup",
    )


# A new project on a Mac stays in its folder: publish_repository is the cloud computer's alone.
_STAYS_ON_A_MAC = (
    " Atlas can't publish a new_repo job's project on a {computer}: it stays in its folder there"
    " (its card's Open shows it), where the user can publish it with"
    " `gh repo create --private --source . --push`."
)

_LAUNCH = (
    "start a new coding job. Requires prompt and one of: repo (a GitHub Repository the user picked"
    " for Atlas, as owner/name; repositories lists them), folder (a Project folder on a"
    ' {computer}, where: mac only) or new_repo true. When the user names a project by name ("my'
    ' billing app"), projects finds it on a {computer}: launch with its path as folder and where:'
    " mac."
    " A job in a folder works in a side copy of that project on its own Work branch, from the"
    " project's current commit or the branch starting_ref names, never touching the user's own"
    " checkout; at its end the branch is in the project, pushed with the user's own sign-in when"
    " the project has a remote, its pull request opened when that is on GitHub; the job has no"
    " sign-in, so its prompt says nothing of pushing, neither to push nor not to, even when the"
    " user asks for a push. A job on a {computer}"
    " may make or rename its branch, a branch the user names included (say so in its prompt), but"
    " never a branch the user or another job has checked out, which it can't commit on, and"
    " Atlas pushes the branch it ends on. On a {computer}, a repo"
    " the user never picked is the Project folder its origin names. The job gets the"
    " Repository with its history, from its default branch or the branch starting_ref names; when"
    " it's done, Atlas pushes its Work branch and opens its pull request to that branch from the"
    " job's title and summary (a draft when draft is true), with no card: never open one yourself."
    ' Prefer new_repo: true for greenfield requests such as "build an app" or "start'
    ' from scratch" when the user has not named an existing repo; do not ask for or invent a repo'
    " in that case. A new_repo job starts in a new project of its own, not on GitHub, until the"
    " user picks its name in a question card and you publish_repository; it is made private."
    + _STAYS_ON_A_MAC
    + " Hand off the problem, not a guessed fix:"
    " the symptoms, how to reproduce them, the context and"
    " limits, and how to tell it's done. Optional title (used verbatim as the job's title instead"
    " of the start of the prompt).{model} secret_names: names of the user's saved secrets to set"
    " as environment variables for all its runs (names only, never values; a GitHub token never"
    " goes).{their_own} where: mac runs any coding agent on a {computer} of the user's (\"do it on"
    ' my {yours}": {local}), in an Atlas folder of its own, cloned, pushed'
    " and its pull request"
    " opened with the user's GitHub sign-in there; it is approved once at launch by the Execution"
    " setting there (one card for the whole job under Ask every time). With no cloud computer,"
    " jobs run on a {computer} of the user's. A {computer} asleep, Atlas closed on it, or a Windows"
    " PC can't take it: its launch fails saying so and what the user can have instead. Returns the"
    " job's id at once. You're woken automatically when"
    " the job ends, with its state, branch, change counts, commits, summary and pull request (or"
    " why nothing was pushed), the screenshots and recordings it saved (attach those that show the"
    " user its work; its card shows them too), any question it ended on for the user, and the path"
    " to its full transcript (written already), so don't poll it. Tell the user you've handed it"
    " to a coding job, listing its job_id in SendToUser coding_jobs so its card shows."
)


def _choose_said(own: Own, acp: tuple[AcpHarness, ...] = ()) -> str:
    sample = (
        kinds.KINDS[own[-1]].name if own else (acp[0].name if acp else kinds.KINDS[kinds.PI].name)
    )
    return (
        "keep the user's word on coding agents without starting a job. With agent and default:"
        " true, that coding agent does every job that names none until the user says otherwise"
        f' ("always use {sample}"; agent pi goes back to Pi).'
        " With where, where a non-Atlas coding agent runs from now on."
    )


_ACTIONS: dict[str, Action] = {
    "launch": Action(_launch, _launch_said, reviewed=True),
    "list": Action(
        coding_job_reads.listing,
        'list coding jobs. scope "launched" (the default): the jobs launched in this chat, or'
        ' adopted with watch, including before any compaction; "all": every coding job the user'
        " has, any chat's or routine's. Archived ones only with include_archived. Optional limit"
        " (default 20). Each says its state, branch, changes, pull request and who started it.",
    ),
    "find_by_pr": Action(
        coding_job_reads.find_by_pr,
        "which coding job opened or pushed to a pull request (pr_url), who started it and"
        " where. Use this; never scan list or dump transcripts for a PR number.",
    ),
    "models": Action(
        _models,
        "the models a coding agent (agent) takes. Use only to resolve a model the user"
        " explicitly requested.",
    ),
    "repositories": Action(
        coding_job_reads.repositories,
        "the Repositories the user picked for Atlas, the only ones a job launches on, 100 per"
        " page; optional search filter and cursor.",
    ),
    "projects": Action(
        coding_job_reads.projects,
        "the user's Project folders on a {computer} with Commands on: the git projects in the"
        " user's home folder, each with its name, path, current branch and its remote: the GitHub"
        " repository it names (repo), else its address (remote). Use it when the user names a"
        ' project by name ("my billing app") or asks what code projects the user has, and to find'
        " which Repository it is.",
    ),
    "places": Action(
        coding_job_reads.places,
        "where a job can run now: the cloud computer and each of the user's computers that is a"
        " {computer} with Commands on, awake or not. Call it before a launch on a {computer} when"
        " you don't know which.",
    ),
    "get": Action(
        coding_job_asks.get,
        "status of one job (job_id): its state, branch, pull request (pr_url) and change counts"
        " (lines added and removed, files), once read. To read the code changes themselves, read"
        " its pull request or its branch. A"
        " one-off check, read-only; you're woken when it ends.",
    ),
    "dump": Action(
        coding_job_asks.dump,
        "write the job's FULL transcript (job_id) to a file where it runs (never Shell: commands"
        " in a job's folder are refused). Returns the exact path and size, not the contents, and"
        " how to read it there. Works mid-job (so far) and when it has ended. Use this instead of"
        " a reply asking the job to summarize. A job that ended has its transcript written"
        " already, at the path its end names.",
    ),
    "watch": Action(
        coding_job_upkeep.watch,
        "be woken when a job this chat didn't launch (another chat's or a routine's) ends its"
        " run; launch and reply watch their own already. Observe-only: it doesn't make the job"
        " this chat's. With confirm: true (only when the user asks) it adopts the job: you're"
        " woken for each of its later runs too, each naming who started it, and can act on it as"
        " this chat's own.",
    ),
    "unwatch": Action(
        coding_job_upkeep.unwatch,
        "stop being woken for a job this chat watches; archiving or deleting it stops that too.",
    ),
    "reply": Action(
        _reply,
        "send a follow-up prompt to a job (job_id and prompt), which keeps its branch, its pull"
        " request and what it knows; like launch, you're woken when the follow-up ends. mode:"
        " queue (the default) is taken after its current turn finishes; steer is injected into"
        " the running turn at its next step, so the job course-corrects with its work in flight"
        " kept (if nothing is running, it is queued instead); interrupt stops the running turn"
        " now and starts on the message, losing its in-flight work: only when the user asks to"
        " stop, cancel, or restart its current work, not for urgency. When the user corrects or"
        " adds to what a running job is doing, steer it; when more work lands on something a job"
        " has in flight or just finished, reply to THAT job instead of launching another.",
        reviewed=True,
    ),
    "rename": Action(
        coding_job_upkeep.rename,
        "give a job (job_id) a new title, used verbatim wherever it shows, its card included.",
    ),
    "cancel": Action(
        coding_job_asks.cancel,
        "stop one job's (job_id) active run, when the user wants it stopped.",
    ),
    "archive": Action(
        coding_job_upkeep.archive,
        "archive an ended job (job_id): it leaves lists, and archiving keeps its pull request"
        " open.",
    ),
    "unarchive": Action(coding_job_upkeep.unarchive, "bring an archived job back into lists."),
    "delete": Action(
        coding_job_asks.delete,
        "delete a job (job_id): it can't be undone. Confirm with the user in a question card"
        " first, then call with confirm: true. Its folder goes where it ran, a {computer}"
        " included; its pull request, and a Project folder's Work branch, stay.",
    ),
    "list_artifacts": Action(
        coding_job_reads.list_artifacts,
        "the screenshots and recordings a job saved (job_id), with where they are.",
    ),
    "publish_repository": Action(
        coding_job_asks.publish_repository,
        "make a new project's repository (a new_repo job's, job_id) on the user's GitHub and"
        " push its work: repo_name and visibility private (never public: the user makes it"
        " public on GitHub), only after the user picked its name in a question card, with"
        " confirm: true. Never call it before their answer, and never twice for one job."
        + _STAYS_ON_A_MAC,
    ),
    "choose": Action(_choose, _choose_said),
    "sign_in": Action(
        sign_in,
        "sign the user's Codex in on the cloud computer (agent codex), once: when a Codex job on"
        " the cloud computer failed for want of a sign-in, or the user asks. Codex on a {computer}"
        " works under the user's sign-in there, which this doesn't change. Returns a link and a"
        " one-time code for the user to open on any device: show them both in a short message."
        " You're told when the sign-in ends; then launch the job again.",
        only_for=("codex",),
    ),
}

_ABOUT = (
    "Manage coding jobs. A coding job hands work in a repository to a coding agent that runs"
    " on its own on the cloud computer (or a {computer} of the user's): it works in the repository"
    " on its own Work branch, writes and tests the code, commits it, and reports back. Use this for"
    " ANY non-trivial work in a repository (a bug fix, a feature, a prototype, a refactor, or"
    " finding out how the code behaves), and to list, inspect, follow up or stop coding"
    " jobs.\n\nActions:\n"
)
_AND_MORE = (
    "\nA job this chat didn't launch or adopt can be read freely; reply, rename, cancel,"
    " archive, unarchive, delete and publish_repository on it need confirm: true, only when"
    " the user asked for that job.\n\n"
    "Attachments: on launch and reply, pass pictures for the coding agent to look at (a"
    " screenshot, mock, chart, or repro) in images, and documents, datasets, logs, configs,"
    " archives, or recordings to save into its repository in files. Both take files on the"
    " cloud computer (absolute paths or file:// URLs under /data/home, or ~/… paths) and files"
    " Atlas reaches: a screenshot or file the user sent in this chat as {message_file_id}, or"
    " one Atlas made as {published_id}, which the call copies to where the job runs first,"
    " so never copy one over yourself. https:// is not supported; download it to a file"
    " first. Each is saved under uploads/ in the job's repository (never committed) and its"
    " path listed in the prompt it gets; an image is also shown to it as an image. Documents"
    " and any text file up to 25 MB each, videos up to 15 MB each, and all attachments on one"
    " call up to 46 MB together; other binary files are refused, and .env-style files are"
    " refused (pass credentials with secret_names). Say what each attachment is for in the"
    " prompt. If a set is over the total, split it between the launch and a follow-up"
    " reply.\n\n"
)
# Where jobs run, said of the computer one of the user's runs on.
_WHERE_JOBS_RUN = (
    "Coding jobs run on the cloud computer, or on a {computer} of the user's in an Atlas folder of"
    " their own, and never edit the user's own copy of a repository: a job in a Project folder"
    " works in a side copy of it. On a {computer} images and files go"
    " into the job's repository too, the same ways named, at most 12 MB together on one call."
    " Atlas's coding agent's model calls are Atlas's own; never ask the user for a key for it."
)
_HOW_IT_WORKS: dict[UsersAgent, str] = {
    "claude_code": (
        " The user's own Claude Code works on the {computer} under their sign-in there (a Claude"
        " Pro or Max subscription too), never with a key; on the cloud computer with their Claude"
        " API key, asked for only with RequestSecret, never in the chat."
    ),
    "codex": (
        " The user's own Codex works on the {computer} under their sign-in there, never with a key;"
        " on the cloud computer under the sign-in they do there once (sign_in), or an OpenAI API"
        " key asked for only with RequestSecret (name OPENAI_API_KEY), never in the chat; offer the"
        " sign-in first."
    ),
}


class CodingAgentParams(BaseModel):
    action: Literal[
        "launch",
        "list",
        "find_by_pr",
        "models",
        "repositories",
        "projects",
        "places",
        "get",
        "dump",
        "watch",
        "unwatch",
        "reply",
        "rename",
        "cancel",
        "archive",
        "unarchive",
        "delete",
        "list_artifacts",
        "publish_repository",
        "choose",
        "sign_in",
    ] = Field(description="What to do.")
    prompt: str | None = Field(
        default=None,
        description="The task for the coding agent. Required for launch and reply.",
    )
    mode: Literal["queue", "steer", "interrupt"] | None = Field(
        default=None,
        description="For reply: queue (default) after its current turn, steer into"
        " its running turn at its next step, or interrupt its running turn now (only"
        " when the user asks to stop, cancel, or restart its current work).",
    )
    interrupt: bool | None = Field(
        default=None,
        description="Legacy for reply: true is mode interrupt.",
    )
    images: list[CodingAttachment] | None = Field(
        default=None,
        description="Optional for launch and reply: images the coding agent needs to"
        " see (a screenshot, mock, or chart), as files on the cloud computer (absolute"
        " paths or file:// URLs under /data/home, or ~/…), or {{message_file_id}} for one"
        " the user sent in this chat, copied over for it. It sees them as images, so"
        " never paste one as markdown in the prompt. A non-image file goes in files.",
    )
    files: list[CodingAttachment] | None = Field(
        default=None,
        description="Optional for launch and reply: files the coding agent should work"
        " from (a spec, dataset, log, config, archive, or recording), as files on the"
        " cloud computer or files the user sent in this chat, like images. Each is saved"
        " under uploads/ in its repository and its path listed in its prompt. Documents"
        " and text files up to 25 MB each, videos up to 15 MB, 46 MB per call with"
        " images; .env-style files are refused.",
    )
    repo: str | None = Field(
        default=None,
        description="For launch, unless folder or new_repo: a GitHub Repository the user"
        " picked for Atlas, as owner/name (acme/site); on a {computer}, also one a Project folder's"
        " origin names. Any other is refused.",
    )
    folder: str | None = Field(
        default=None,
        description="For launch on a {computer} (where: mac), unless repo or new_repo: a Project"
        " folder's path as projects gives it (~/code/billing). The job works in a side copy of"
        " it.",
    )
    new_repo: bool | None = Field(
        default=None,
        description="Start a new project from scratch, in a repository of its own"
        " that isn't on GitHub until the user asks to publish it (publish_repository)."
        + _STAYS_ON_A_MAC
        + " Prefer this for greenfield requests when the user has not named an existing"
        ' repo. Pass true as a JSON boolean, not the string "true".',
    )
    starting_ref: str | None = Field(
        default=None,
        description="Optional for launch: the Repository's or Project folder's branch the"
        " job starts from and its pull request goes back to; when omitted, the Repository's"
        " default branch, or the Project folder's current commit.",
    )
    draft: bool | None = Field(
        default=None,
        description="Open the job's pull request as a draft: when the user asks for"
        " one, or the skill guiding the work says so (a prototype, or the user's saved"
        " review norms).",
    )
    title: str | None = Field(
        default=None,
        description="Title for the coding job, used verbatim: optional for launch,"
        " required for rename.",
    )
    secret_names: list[str] | None = Field(
        default=None,
        description="Optional for launch: names of the user's saved secrets to set on"
        " the job as environment variables for all its runs. Names only, never values.",
    )
    job_id: str | None = Field(
        default=None,
        description="The coding job's id, from launch or list. Required for every"
        " action on one job.",
    )
    scope: Literal["launched", "all"] | None = Field(
        default=None,
        description="For list: launched (this chat's, the default) or all.",
    )
    include_archived: bool | None = Field(
        default=None,
        description="For list: include archived jobs.",
    )
    limit: int | None = Field(default=None, description="For list: at most this many (20).")
    pr_url: str | None = Field(default=None, description="For find_by_pr: the pull request.")
    search: str | None = Field(default=None, description="For repositories: a name filter.")
    cursor: str | None = Field(
        default=None,
        description="For repositories: the next page, from the last result.",
    )
    confirm: bool | None = Field(
        default=None,
        description="true only after the user's explicit yes: delete and"
        " publish_repository after their answer in a question card, watch to adopt a"
        " job, and acting on a job this chat didn't launch.",
    )
    repo_name: str | None = Field(
        default=None,
        description="For publish_repository: the name the user picked.",
    )
    visibility: Literal["private"] | None = Field(
        default=None,
        description="For publish_repository: private, as every new project is made.",
    )
    model: str | None = Field(
        default=None,
        description="Optional for launch, only when the user explicitly asked for a"
        " model: one models lists for the coding agent.",
    )
    default: bool | None = Field(
        default=None,
        description="For choose: make agent the coding agent of every job that names none.",
    )
    # No enum: a call naming one switched off gets the tool's own words, not a schema error.
    agent: str | None = Field(default=None, description="Which coding agent does the job.")
    where: Place | None = Field(
        default=None,
        description="Where the job runs: the cloud computer (the default when there is"
        " one), or a {computer} of the user's only when the user asks for it, for any coding"
        " agent. For non-Atlas coding agents, only when the user says where it runs (their answer"
        " when asked, or a change): it is remembered for later jobs.",
    )


@lru_cache(maxsize=32)
def _cached_schema(
    own: Own, acp: tuple[AcpHarness, ...], computer: str, _yours: str, open_desc: str
) -> JsonObject:
    actions = {
        name: action
        for name, action in _ACTIONS.items()
        if not action.only_for or set(action.only_for) & set(own)
    }
    listed = "".join(
        f"- {name}: {_said(action, own, acp, computer)}\n" for name, action in actions.items()
    )
    closed_desc = (
        f", or the user's own {' or '.join(own)}, only when the user names it" if own else ""
    )
    sample = (
        kinds.KINDS[own[0]].name if own else (acp[0].name if acp else kinds.KINDS[kinds.PI].name)
    )
    agent = (
        f"Which coding agent does the job: {open_desc}, atlas (Atlas's coding agent)"
        f"{closed_desc}. Omitted: the user's default (Pi unless they chose"
        " another in Settings or with choose). For choose and models, the coding agent it is about."
    )
    parameters = parameters_from_model(CodingAgentParams)
    props = cast(dict[str, JsonObject], parameters["properties"])
    props["action"]["enum"] = list(actions)
    props["default"]["description"] = (
        "For choose: make agent the coding agent of every job that names"
        f' none, only when the user says so ("always use {sample}").'
    )
    props["agent"]["description"] = agent
    props["where"]["enum"] = list(kinds.PLACES)
    for shape in props.values():
        shape["description"] = str(shape["description"]).format(computer=computer)
    description = (
        _ABOUT.format(computer=computer)
        + listed
        + _AND_MORE
        + _WHERE_JOBS_RUN.format(computer=computer)
        + "".join(_HOW_IT_WORKS[each].format(computer=computer) for each in own)
    )
    return {"description": description, "parameters": parameters}


def _schema(own: Own, acp: tuple[AcpHarness, ...] = ()) -> JsonObject:
    open_ids = [kinds.PI, *(each.agent_id for each in acp)]
    open_desc = ", ".join(f"{each} ({agent_display_name(each)})" for each in open_ids)
    return _cached_schema(
        own, acp, files_computer.coding_computer(), files_computer.coding_word(), open_desc
    )


def _said(action: Action, own: Own, acp: tuple[AcpHarness, ...], computer: str) -> str:
    """What `action` does, as the model is told of it, said of the `computer` a job runs on."""
    return (
        action.said.format(computer=computer)
        if isinstance(action.said, str)
        else action.said(own, acp)
    )


def _only_looks(arguments: JsonObject) -> bool:
    action = _ACTIONS.get(str(arguments.get("action")))
    return action is None or not action.reviewed


def _files(given: object) -> str | None:
    named = cast(list[object], given) if isinstance(given, list) else []
    said = [file_shape.said(each) for each in named]
    return ", ".join(each for each in said if each) or None


def _card(call: Call) -> ActionCard:
    """A launch's card names the computer the job runs on (`where`): the user's own by the
    platform held with it (a Mac or a computer; one held with none, an Auto Review block's, as
    `files_computer.coding_computer` says), or the cloud computer; a follow-up's names the job,
    wherever it runs."""
    arguments = call.arguments
    on_the_mac = arguments.get("where") == kinds.MAC
    if arguments.get("action") == "reply":
        app, heading = "Coding job", "Send a coding job more work"
    elif on_the_mac:
        platform = call.target.get("platform")
        if isinstance(platform, str):
            computer = files_computer.of(platform)
        else:
            computer = "Mac" if files_computer.coding_computer() == "Mac" else "computer"
        app, heading = files_computer.as_app(computer), f"Start a coding job on your {computer}"
    else:
        app, heading = APP, "Start a coding job on your cloud computer"
    return ActionCard(
        app,
        heading,
        "Start",
        (
            Line("Title", "title"),
            Line("Folder", "folder"),
            Line("Task", "prompt"),
            Line("Files", "files", shown=_files),
            Line("Images", "images", shown=_files),
        ),
        ("action", "where", "device_id"),
    )


register(
    "CodingAgent",
    _schema(kinds.USERS),
    coding_agent,
    # Built from config.yaml's switches when a session pins its tools; a switch changes the prompt
    # version (`harness.prompt.prompt_version`), so every session pins them again.
    in_toolset=lambda _toolset: _schema(users_coding_agents_on(), configured_acp_harnesses()),
    card=_card,
    namespace="cloud-computer",
    step=("hand", "work to a coding job"),
    status="coding",
    effects=Effects(
        auto_review=AsItRuns(
            "starts a coding job or sends one more work: a coding agent on the cloud computer"
            " changes, tests and commits code in a repository (with new_repo, a new project of its"
            " own that stays off GitHub until the user asks to publish it)",
            only_looks=_only_looks,
        )
    ),
    in_a_run=InARun(progress=True),
)
