"""`CodingAgent`'s reads that ask nothing of a job where it runs, Grok Bot's CloudAgent's read-only
actions: `list` (this chat's jobs, or every job, archived ones only when asked), `find_by_pr` (the
job whose work went to a pull request, and who started it), `models` (what a coding agent may be
told to use, only when the user asked for a model), `repositories` (the Repositories the user
picked, searchable), `places` (where a job can run now: the cloud computer and each of the user's
Macs with Commands on, awake or not; Grok Bot's `workers` and `environments` as one read) and
`list_artifacts` (the screenshots and recordings a job saved, as last read)."""

import json

from atlas.coding_agent_kinds import KINDS, coding_agent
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
from atlas.tools.computer_commands import COMMANDS
from atlas.tools.connected import using
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.tool_outcome import tool_error

# Grok Bot's list default and most.
_LISTED = 20
_MOST_LISTED = 100
# Grok Bot's repositories page.
_REPOSITORIES_PAGE = 100


def listing(args: JsonObject, context: ToolContext) -> str:
    """Grok Bot's list: scope launched (this chat's jobs, the ones it adopted among them) or all,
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
        said["message"] = (
            "No picked Repository matches. A job launches only on a Repository the user picked"
            " for Atlas; a GitHub not connected or a Repository not picked is asked for with"
            " AskToConnect (connector github)."
        )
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
        mac = device.platform != "windows"
        listed.append(
            {
                "where": "mac" if mac else "windows",
                "name": device.name,
                "device_id": device.id,
                "ready": mac and device.id in on_line,
                "why_not": None
                if mac and device.id in on_line
                else "Coding jobs run only on a Mac."
                if not mac
                else "Asleep, or Atlas isn't running on it.",
            }
        )
    said: JsonObject = {"places": listed}
    if not listed:
        said["message"] = (
            "No place can run a coding job: this Atlas has no cloud computer and none of the"
            " user's Macs has Commands on."
        )
    return json.dumps(said, ensure_ascii=False)


def list_artifacts(args: JsonObject, context: ToolContext) -> str:
    """The screenshots and recordings the job saved, as its end (or last read) says, with where
    they are."""
    job = named(args, context, acts=False)
    if isinstance(job, str):
        return job
    found = job.result.artifacts if job.result else ()
    where = "the user's Mac" if job.place == "mac" else "the cloud computer"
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
