"""A coding job's folder is the job's, never Atlas's to look in or work in: any call naming a path
into one is refused before it runs and points to the job. Grok Bot never works in a repository on
its own computer, "That covers looking as well as writing" (`code-changes` SKILL.md:4-7), and more
work goes to the agent by reply (.scratch/coding-agents/research/grok-bot-coding.md §3). The round
2 verify saw Atlas read a job's changes, run its tests and zip it with Shell in its folder after it
ended; the round 3 verify saw it list, search, read and copy a Mac job's files with the Mac's file
tools. So the rule reads every path a call takes, whatever its tool: the arguments a file tool
names, a command and the folder it runs in, a copy's source, nested ones included. Both machines
keep jobs in the home folder's `coding-jobs/`: the cloud computer's `~/coding-jobs/<job id>` with
its `.tmp`, `.transcript.jsonl` and `.work.bundle` beside it, the Mac's
`~/Atlas/coding-jobs/<job id>`. Open: a job's file handed on as it is, attached to a message
(SendToUser) or by any argument its tool declares `hands_on` (an email, Slack or text
attachment, an upload's file, a Task's file attachments), which is no look into the repository
and goes through the rest of the action decision as any file does; CodingAgent itself; and, to
the read tools alone, the transcript CodingAgent's `dump` hands over: the job's record, not its
repository."""

import re
from collections.abc import Collection, Iterator
from typing import cast

from atlas.home_paths import CODING_JOBS
from atlas.tools.declarations import hands_on
from atlas.tools.registry import JsonObject
from atlas.tools.toolsets import CODING_AGENT

# The tools whose paths into a job's folder are the job's own business or the user's to see.
_OPEN = frozenset({CODING_AGENT, "SendToUser"})
# The jobs' folder as a path segment (`~/coding-jobs`, `…/Atlas/coding-jobs/…`, `coding-jobs/x`),
# the job named in it when there is one, and what follows in its path.
_JOBS_FOLDER = re.compile(
    rf"(?<![\w.-])(?:(?<=/){re.escape(CODING_JOBS)}(?![\w.-])|{re.escape(CODING_JOBS)}(?=/))"
    r"(?:/(job-[0-9a-f]+)([^\s'\"`;|&<>()]*))?",
    re.IGNORECASE,
)
# What follows a job's id in the path of its transcript: beside its folder on the cloud computer,
# in it on the Mac. Only the read tools read it; a command on it is refused like any other.
_TRANSCRIPT = frozenset({".transcript.jsonl", "/transcript.jsonl"})
_READ_TOOLS = ("Read", "SearchFiles")


def refusal(name: str, arguments: JsonObject, offered: Collection[str]) -> str | None:
    """Why the call of `name` with `arguments` can't run: a path it names is in a coding job's
    folder. What it says to do instead fits a run `offered` those tools: the job's own reads and
    replies, or, for a Subagent with no CodingAgent, its report. None for any other call."""
    if name in _OPEN:
        return None
    handed_on = hands_on(name)
    looked_at = {key: value for key, value in arguments.items() if key not in handed_on}
    job = _into_a_jobs_folder(looked_at, transcript=name in _READ_TOOLS)
    if job is None:
        return None
    named = f" ({job})" if job else ""
    said = (
        f"That path is in a coding job's folder{named}, so nothing ran: the job's folder is the"
        " job's to work in, not yours, looking as well as writing, while it runs and after it ends."
    )
    if CODING_AGENT not in offered:
        return (
            f"{said} Leave it: say in your report what you needed from it, and the main agent"
            " asks the job."
        )
    return (
        f'{said} Go by the job with CodingAgent: "get" reads what it did (its state, changes,'
        ' commits and summary), "list_artifacts" lists the screenshots and recordings it saved,'
        ' and "reply" sends it more work (list or explain its files, run its tests, package it,'
        " show it running), which it does with its own branch and context. To show the user a"
        " file it made, attach that file's path in SendToUser."
    )


def _into_a_jobs_folder(arguments: JsonObject, *, transcript: bool) -> str | None:
    """The job whose folder a path in `arguments` is in ("" for the jobs' folder itself), a job's
    transcript only when not `transcript`; None when none is."""
    for said in _texts(arguments):
        for found in _JOBS_FOLDER.finditer(said):
            job, rest = found.group(1), found.group(2)
            if job is None or not (transcript and rest in _TRANSCRIPT):
                return job or ""
    return None


def _texts(value: object) -> Iterator[str]:
    """Every text in `value`, inside its lists and objects too."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for each in cast(dict[str, object], value).values():
            yield from _texts(each)
    elif isinstance(value, list):
        for each in cast(list[object], value):
            yield from _texts(each)
