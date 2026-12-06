"""`CodingAgent`'s reads that ask nothing of a job where it runs, its read-only
actions: `list` (this chat's jobs, or every job, archived ones only when asked), `find_by_pr` (the
job whose work went to a pull request, and who started it), `models` (what a coding agent may be
told to use, only when the user asked for a model), `repositories` (the Repositories the user
picked, searchable), `places` (where a job can run now: the cloud computer and each of the user's
Macs with Commands on, awake or not), `projects` (the user's Project folders on their Mac, read
there with `coding.projects`) and `list_artifacts` (the screenshots and recordings a job saved,
as last read)."""

import json

from atlas import files_computer
from atlas.coding_agent_kinds import KINDS, MAC, TAKES_CODING_JOBS, coding_agent
from atlas.connections import github
from atlas.connections.reach import NotConnected, reachable
from atlas.devices.devices import Devices
from atlas.integrations.cloud_computer import cloud_computer_configured
from atlas.integrations.errors import ProviderError
from atlas.store import coding_jobs, routines, sessions, tasks
from atlas.store import devices as stored_devices
from atlas.store import github as selections
from atlas.store.coding_jobs import Job
from atlas.tools.arguments import flag, text
from atlas.tools.coding_agent_choice import agent_is, switched_off
from atlas.tools.coding_job_views import artifact, named, shown
from atlas.tools.coding_on_the_mac import asked_projects, the_mac
from atlas.tools.computer_commands import COMMANDS
from atlas.tools.connected import using
from atlas.tools.on_the_mac import on_mac
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error
from atlas.tools.untrusted import FROM_OTHERS

# A list's default and most.
_LISTED = 20
_MOST_LISTED = 100
# The repositories page's size.
_REPOSITORIES_PAGE = 100
# How long the Mac has to answer `projects`: its walk of the home folder stops itself at five
# seconds (desktop/src/main/project-folders/find.ts).
_PROJECTS_S = 30
_PROJECTS_NOT_ON_A_MAC = (
    "Project folders are read only on a Mac or a Linux computer, and the user's computer with"
    " Commands on is {computer}."
)
# The folders of the home folder macOS keeps Atlas out of until the user lets it in.
_GUARDED = {"desktop": "Desktop", "documents": "Documents", "downloads": "Downloads"}


def listing(args: JsonObject, context: ToolContext) -> str:
    """The list: scope launched (this chat's jobs, the ones it adopted among them) or all,
    archived ones only with include_archived, the newest `limit` first."""
    scope = text(args, "scope") or "launched"
    if scope not in ("launched", "all"):
        return tool_error("`scope` is launched (this chat's jobs) or all.")
    limit = _limit(args)
    jobs = coding_jobs.listed(
        context.database,
        context.session_id,
        everyone=scope == "all",
        archived=flag(args, "include_archived"),
        limit=limit,
    )
    shown_jobs = [{**shown(job, job.result), **_started(job, context)} for job in jobs]
    return json.dumps({"jobs": shown_jobs, "count": len(jobs), "scope": scope}, ensure_ascii=False)


def find_by_pr(args: JsonObject, context: ToolContext) -> str:
    """The job whose work went to the pull request `pr_url`, who started it and where, without
    scanning lists or transcripts."""
    url = text(args, "pr_url")
    if url is None:
        return tool_error("Give the pull request's `pr_url`.")
    found = coding_jobs.with_pull_request(context.database, url)
    if not found:
        return json.dumps(
            {
                "pr_url": url,
                "jobs": [],
                "message": "No coding job of Atlas's opened or pushed to this pull request: a"
                " person or another tool did.",
            },
            ensure_ascii=False,
        )
    return json.dumps(
        {
            "pr_url": url,
            "jobs": [
                {
                    **shown(job, job.result),
                    **_started(job, context),
                    **({"deleted": True} if job.deleted_at is not None else {}),
                }
                for job in found
            ],
        },
        ensure_ascii=False,
    )


def models(args: JsonObject, _context: ToolContext) -> str:
    """The models a coding agent may be told to use: only to resolve one the user asked for."""
    agent = coding_agent(text(args, "agent") or "atlas")
    if agent is None:
        return tool_error(agent_is())
    if (off := switched_off(agent)) is not None:
        return tool_error(off)
    kind = KINDS[agent]
    return json.dumps(
        {"agent": kind.name, "models": list(kind.models or ()), "message": kind.models_said},
        ensure_ascii=False,
    )


async def repositories(args: JsonObject, context: ToolContext) -> str:
    """The Repositories the user picked for Atlas, the only ones a job launches on, matching
    `search` when given, a page at a time (`cursor`, the next page's number)."""
    search = (text(args, "search") or "").lower()
    cursor = text(args, "cursor") or ""
    page = int(cursor) if cursor.isdigit() else 0
    found: list[JsonObject] = []
    try:
        for line in reachable(using(context), "repositories"):
            picked = set(selections.selected(context.database, line.connection.id))
            for repository in await github.available(line):
                name = str(repository["full_name"])
                if int(repository["id"]) in picked and search in name.lower():
                    found.append({"repo": name, "account": line.account})
    except (NotConnected, ProviderError) as error:
        return tool_error(str(error))
    start = page * _REPOSITORIES_PAGE
    chunk = found[start : start + _REPOSITORIES_PAGE]
    said: JsonObject = {"repositories": chunk, "count": len(found)}
    if start + _REPOSITORIES_PAGE < len(found):
        said["cursor"] = str(page + 1)
    if not found:
        said["message"] = "No picked Repository matches."
    return json.dumps(said, ensure_ascii=False)


def places(_args: JsonObject, context: ToolContext) -> str:
    """Where a job can run now: the cloud computer, when this Atlas has one, and each of the
    user's computers with Commands on, awake (Atlas running there) or not."""
    listed: list[JsonObject] = []
    if cloud_computer_configured():
        listed.append({"where": "cloud_computer", "name": "the cloud computer", "ready": True})
    devices = context.devices
    on_line = (
        {each.device_id for each in devices.switched_on(COMMANDS)}
        if isinstance(devices, Devices)
        else set[str]()
    )
    for device in stored_devices.with_connector(context.database, COMMANDS):
        takes = device.platform in TAKES_CODING_JOBS
        listed.append(
            {
                "where": MAC if takes else device.platform,
                "name": device.name,
                "device_id": device.id,
                "ready": takes and device.id in on_line,
                "why_not": None
                if takes and device.id in on_line
                else "Coding jobs run only on a Mac or a Linux computer."
                if not takes
                else "Asleep, or Atlas isn't running on it.",
            }
        )
    said: JsonObject = {"places": listed}
    if not listed:
        said["message"] = (
            "No place can run a coding job: this Atlas has no cloud computer and none of the"
            f" user's {files_computer.coding_computer()}s has Commands on."
        )
    return json.dumps(said, ensure_ascii=False)


async def projects(args: JsonObject, context: ToolContext) -> str:
    """The user's Project folders on their Mac with Commands on: each git project's name, path,
    branch and its remote (its origin): the GitHub repository it names, else its address, read
    there without running git."""
    mac = the_mac(args, context, not_a_mac=_PROJECTS_NOT_ON_A_MAC)
    if isinstance(mac, str):
        return tool_error(mac)
    answered = await asked_projects(context, mac)
    if isinstance(answered, str):
        return answered
    found = answered.result
    folders: list[JsonObject] = [
        {
            "name": each["name"],
            "path": each["path"],
            "branch": each["branch"],
            **_remote(each["origin"]),
        }
        for each in found["folders"]
    ]
    return json.dumps(
        {
            **on_mac(answered),
            "project_folders": folders,
            "message": _projects_said(folders, found, answered.device_name),
            "untrusted": FROM_OTHERS,
        },
        ensure_ascii=False,
    )


def _remote(origin: JsonObject) -> JsonObject:
    """A Project folder's remote, its origin: `repo` on GitHub, else `remote`, its address, or
    null for none."""
    if origin["kind"] == "github":
        return {"repo": origin["repo"]}
    return {"remote": origin["address"] if origin["kind"] == "other" else None}


def _projects_said(folders: list[JsonObject], found: JsonObject, mac: str) -> str:
    said = (
        f"The git projects in the user's home folder on {mac}. Call one by its name to the user,"
        " never its whole path. repo is the GitHub repository a project's remote names; remote is"
        " the address of a project's remote that isn't on GitHub, null where it has none. Atlas"
        " pushes a job's branch to its project's remote, opening a pull request only on GitHub."
        if folders
        else f"No project folder (a folder holding .git) is in the user's home folder on {mac}."
    )
    if any(each["branch"] is None for each in folders):
        said += " A null branch is a project whose HEAD is on a commit, not a branch."
    if found["cut"]:
        said += " The search stopped at its limit, so there may be more."
    if found["not_allowed"]:
        names = [_GUARDED[each] for each in found["not_allowed"]]
        listed = ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else names[0]
        said += (
            f" macOS hasn't let Atlas into {listed} yet, so nothing there was looked at: the user"
            " allows Atlas into them in System Settings, Privacy & Security, Files and Folders."
        )
    return said


def list_artifacts(args: JsonObject, context: ToolContext) -> str:
    """The screenshots and recordings the job saved, as its end (or last read) says, with where
    they are."""
    job = named(args, context, acts=False)
    if isinstance(job, str):
        return job
    found = job.result.artifacts if job.result else ()
    where = (
        f"the user's {files_computer.coding_computer()}"
        if job.place == MAC
        else "the cloud computer"
    )
    return json.dumps(
        {
            "job_id": job.job_id,
            "artifacts": [artifact(each) for each in found],
            "message": f"Paths on {where}: attach one in SendToUser by its path exactly as"
            " written here." + ("" if job.result else " Its own list comes with its end."),
        },
        ensure_ascii=False,
    )


def _started(job: Job, context: ToolContext) -> JsonObject:
    """Who started the job, as a chat of the user's, a routine, or Atlas's own work, and whether
    this chat launched it."""
    task = tasks.find(context.database, job.task_id)
    if task is None:
        return {}
    if task.session_id == context.session_id:
        return {"started_by": "this chat"}
    source = sessions.sources(context.database, [task.session_id]).get(task.session_id)
    routine = routines.of_task(context.database, job.task_id)
    if routine is not None:
        return {"started_by": f"the routine “{routine.name}”"}
    return {"started_by": "another chat" if source == "chat" else "Atlas's own work"}


def _limit(args: JsonObject) -> int:
    given = args.get("limit")
    if isinstance(given, int) and not isinstance(given, bool) and given > 0:
        return min(given, _MOST_LISTED)
    return _LISTED
