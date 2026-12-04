"""A file on the user's Mac that SendToUser attaches, looked for on that Mac as it is sent, failing
the send when it can't. The model wrote a coding job's `~/Atlas/coding-jobs/…` paths out
as `/Users/other/…`, a user that Mac doesn't have, or as `file:///Users/<user>/…`, and the chat
showed "This file isn't available" for 8 of 9 images (live run 2026-11-12-23-39-36-5395).

A file in a Mac coding job's folder is looked for through the job itself (`coding.status`, the
screenshots and recordings it saved, whatever Files is switched to), as the desktop shows a job's
files, and goes as the job names it. Any other file is looked for by listing its folder
(`files.list` through Files), never by reading it, so a file only in iCloud isn't downloaded to be
sent; only in a folder too big to list whole is it read, briefly. Either answer spells the path as
the user sees it, `~/…` under the home folder, which the chat's file tile opens; a path that isn't
there is refused in plain words naming it."""

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

from atlas import files_computer
from atlas.coding_agent_kinds import MAC
from atlas.devices.devices import ENGINE_DEVICE_ID
from atlas.store import coding_jobs
from atlas.store.coding_jobs import Job
from atlas.tools.computer_commands import COMMANDS
from atlas.tools.on_the_mac import ask_mac
from atlas.tools.registry import JsonObject, ToolContext, parse_arguments

_FILES = "mac_files"
# A Mac job's folder (`~/Atlas/coding-jobs/<job id>`) however the home folder is spelled, and the
# path within it.
_IN_A_JOB = re.compile(r"(?:^|/)Atlas/coding-jobs/(job-[0-9a-f]+)/(.+)$")
_STATUS_S = 30
_LIST_S = 30
# The most entries files.list gives; a folder holding more is looked into by a read.
_MOST_LISTED = 200
# A read of the file's first chunk when its folder is too big to list whole: a file only in iCloud
# is downloaded first, so the wait is short and its end says so.
_READ_S = 15
_AS_GIVEN = (
    "Attach a file on the user's {computer} by its path exactly as the tool that found it gave it,"
    " such as ~/Atlas/…, never written out from ~ or as a file:// URL."
)


def _as_given() -> str:
    return _AS_GIVEN.format(computer=files_computer.word())


@dataclass(frozen=True)
class MacFile:
    """A file the Mac has, by its path as the user sees it there."""

    path: str


async def looked_for(path: str, context: ToolContext) -> MacFile | str:
    """The file at `path` on the user's Mac, as the Mac spells its path; or why it can't be
    attached, in words for the model: it isn't there, or no Mac can be asked (none on the line,
    the job's Commands or Files switched off, asleep)."""
    in_a_job = _IN_A_JOB.search(path)
    if in_a_job is None:
        return await _in_its_folder(path, context)
    job = coding_jobs.find(context.database, in_a_job.group(1))
    if job is None or job.place != MAC or job.deleted_at is not None:
        return f"{path} is in no coding job's folder on the user's Mac. {_as_given()}"
    return await _saved_by(job, in_a_job.group(2), path, context)


async def _saved_by(job: Job, within: str, path: str, context: ToolContext) -> MacFile | str:
    """The screenshot or recording `job` saved at `within` its folder, as its Mac names it now."""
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
        return _why(answered)
    artifacts: list[JsonObject] = answered.result.get("artifacts") or []
    saved = [str(each["path"]) for each in artifacts]
    for each in saved:
        found = _IN_A_JOB.search(each)
        if found and found.group(2).strip("/") == within.strip("/"):
            return MacFile(each)
    named = ", ".join(saved) if saved else "none yet"
    return (
        f"{path} isn't a screenshot or recording the job saved, and a message attaches only"
        f" those of a job's files (its card's Open shows the rest). It saved: {named}."
        f" {_as_given()}"
    )


async def _in_its_folder(path: str, context: ToolContext) -> MacFile | str:
    """The file at `path`, found by listing its folder; read briefly only when the folder holds
    more than one listing gives."""
    where = PurePosixPath(path)
    answered = await ask_mac(
        context,
        _FILES,
        "files.list",
        {"path": str(where.parent), "hidden": True, "limit": _MOST_LISTED},
        within_s=_LIST_S,
        changes=False,
    )
    if isinstance(answered, str):
        return _why(answered)
    names = [str(entry["name"]) for entry in answered.result["entries"]]
    name = next((each for each in names if each == where.name), None) or next(
        (each for each in names if each.casefold() == where.name.casefold()), None
    )
    if name is not None:
        return MacFile(f"{str(answered.result['path']).rstrip('/')}/{name}")
    if not answered.result["more"]:
        computer = files_computer.named(answered.device_id == ENGINE_DEVICE_ID)
        return f"{path} isn't on this {computer}. {_as_given()}"
    return await _read_briefly(path, context)


async def _read_briefly(path: str, context: ToolContext) -> MacFile | str:
    """The file at `path`, by its first chunk read within `_READ_S` seconds; past them it is
    refused saying the Mac took too long, as a file only in iCloud may."""
    answered = await ask_mac(
        context,
        _FILES,
        "files.read",
        {"path": path, "fingerprint": None, "offset": 0},
        within_s=_READ_S,
        changes=False,
    )
    if not isinstance(answered, str):
        return MacFile(str(answered.result["path"]))
    why = _why(answered)
    if "didn't answer within" in why:
        icloud = " it may be only in iCloud." if files_computer.on_a_mac() else ""
        return (
            f"{why} Its folder is too big to list whole, so Atlas read it, and the"
            f" {files_computer.word()} took too long:{icloud} Send it again in a minute, or"
            " without it."
        )
    return why


def _why(refused: str) -> str:
    """What a Mac's refusal says, in words for the model; a path it couldn't find says to send
    the path as a tool gave it."""
    said = parse_arguments(refused) or {}
    why = str(said.get("error") or f"the user's {files_computer.word()} didn't say it has it.")
    return f"{why} {_as_given()}" if said.get("code") == "not_found" else why
