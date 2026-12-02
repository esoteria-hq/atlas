"""The Trail's receipts of the calls Auto Review checked as they ran (`store.reviewed_calls`),
worded for What Atlas did with what let each go: one line for each run's typing and clicking on a
website or in an app on the cloud computer, however many steps it took ("Acted on crm.test on the
cloud computer · 2 steps"), and one for each routine or skill saved, routine resumed or run now,
and Subagent started or steered.

Atlas's own steps on its cloud computer, its commands, its deletes there and the pages it only
opened, are its working, read inside the work they belong to, never a line here: live 2026-11-07
a profile's What Atlas did and Today's output were 16 "Ran commands on the cloud computer" and an
"Acted on github.com" that only opened pages, and "acted in your name 18 times" counted them, with
nothing sent anywhere. Grok Bot keeps a step's words in that run's own activity list (atlas-studies
grokbot prompts/real-system-prompt/tools-all/TOOLS.md:3066). Only what acted on a website or app
with nobody deciding it is a Result in Home's Today's output (`went_without_card`): a routine or
skill saved, a Subagent launch, is Atlas's own work, and what the user allowed on its card is
theirs. A coding job's launch keeps no record here: the job is its own (`trail_coding_jobs`). No
network and no model."""

import sqlite3
from dataclasses import replace
from itertools import groupby
from urllib.parse import urlsplit

from atlas.store import reviewed_calls
from atlas.store.reviewed_calls import (
    COMMAND_TOOLS,
    DELETE_TOOL,
    LetGo,
    ReviewedCall,
    on_the_cloud_computer,
)
from atlas.store.skill_review import shown_name
from atlas.store.trail import By, Entry, Link, place_of_session, places
from atlas.tool_names import current_name

# A receipt's record is this and the id of its first call.
REVIEWED = "reviewed:"

_CLOUD_COMPUTER = "the cloud computer"
# Sessions where the user asked for the work themselves.
_ASKED_IN = frozenset({"chat", "compose"})
# Atlas's working steps on its cloud computer, never a line of their own: its commands, a delete
# in its own workspace, a page it only opened.
_WORKING_STEPS = COMMAND_TOOLS | {DELETE_TOOL, "OpenUrl"}
# A saved routine set going again, as its receipt records it (`tools.reviewed_receipts`).
_ROUTINE_STARTED = {
    "UpdateRoutine:update": "Updated",
    "UpdateRoutine:resume": "Resumed",
    "UpdateRoutine:run": "Ran",
    "routine_manage:resume": "Resumed",
    "routine_manage:run_now": "Ran",
}


def receipts(database: sqlite3.Connection) -> list[Entry]:
    """Each receipt, as of its latest call."""
    calls = reviewed_calls.every(database)
    if not calls:
        return []
    sources = dict(database.execute("SELECT id, source FROM sessions").fetchall())
    pages = places(database)
    entries: list[Entry] = []
    acting = [call for call in calls if _acts_on_a_site_or_app(call.tool)]
    for (_, let_go), grouped in groupby(
        sorted(acting, key=lambda call: (call.task_id, call.created_at)),
        key=lambda call: (call.task_id, call.let_go),
    ):
        run = list(grouped)
        first = run[0]
        hosts = list(dict.fromkeys(host for call in run if (host := _host(call.url))))
        steps = f"{len(run)} {'step' if len(run) == 1 else 'steps'}"
        if hosts:
            text = f"Acted on {_and(hosts)} on {_CLOUD_COMPUTER}"
        else:
            text = f"Acted in apps on {_CLOUD_COMPUTER}"
        entries.append(
            _entry(
                first,
                at=run[-1].created_at,
                text=text,
                detail=steps,
                origin="cloud_computer",
                link=place_of_session(pages, sources.get(first.session_id), first.session_id).link,
                out=True,
                result=_undecided(let_go),
            )
        )
    for call in calls:
        # A coding job's launch is its own record (`trail_coding_jobs`), with how the job stands.
        if on_the_cloud_computer(call.tool) or current_name(call.tool) == "CodingAgent":
            continue
        link = place_of_session(pages, sources.get(call.session_id), call.session_id).link
        recorded = _recorded(call.tool)
        if recorded in {"UpdateRoutine:create", "routine_schedule"}:
            text = f"Saved the routine “{call.about}”" if call.about else "Saved a routine"
            entry = _entry(
                call, text=text, origin="routine_saved", link=Link("routines"), result=False
            )
        elif recorded in _ROUTINE_STARTED:
            done = _ROUTINE_STARTED[recorded]
            text = f"{done} the routine “{call.about}”" if call.about else f"{done} a routine"
            entry = _entry(
                call, text=text, origin="routine_saved", link=Link("routines"), result=False
            )
        elif current_name(call.tool) == "UpdateSkill":
            # The app never shows skills: what Atlas saved is how it does a job.
            text = (
                f"Learned how to do “{shown_name(call.about)}”"
                if call.about
                else "Learned how to do something new"
            )
            # Done for the user like the weekly review's: it opens its receipt, which leads to
            # the chat.
            entry = replace(
                _entry(call, text=text, origin="skill_saved", link=link, result=False), done=True
            )
        elif current_name(call.tool) == "MessageSubagent":
            # The user never reads "Subagent" (GLOSSARY): the part of the work, in plain words.
            text = (
                f"Gave new direction on “{call.about}”"
                if call.about
                else "Gave new direction on part of the work"
            )
            entry = _entry(call, text=text, origin="subagent", link=link, result=False)
        else:
            text = f"Started on “{call.about}”" if call.about else "Started on part of the work"
            entry = _entry(call, text=text, origin="subagent", link=link, result=False)
        entries.append(entry)
    # In the user's own chat or Compose press, what Auto Review let go went because they asked
    # (Grok Bot's reviewer lets through what the user asked for, PERMISSIONS.md:164); only work
    # Atlas started itself says Auto Review let it go.
    asked = {REVIEWED + call.id for call in calls if sources.get(call.session_id) in _ASKED_IN}
    return [
        replace(entry, by=By("asked"))
        if entry.id in asked and entry.by is not None and entry.by.kind == "auto_review"
        else entry
        for entry in entries
    ]


def _acts_on_a_site_or_app(tool: str) -> bool:
    """Whether calls of `tool` type or click on a website or in an app on the cloud computer,
    which may change something there; never one of its working steps."""
    return on_the_cloud_computer(tool) and current_name(tool) not in _WORKING_STEPS


def _recorded(tool: str) -> str:
    """A receipt's call as it is recorded now: its tool, and a routine's way after a colon, the
    tool by the name it has now when a receipt kept before a rename names it by an old one."""
    name, colon, way = tool.partition(":")
    return current_name(name) + colon + way


def _entry(
    call: ReviewedCall,
    *,
    text: str,
    origin: str,
    link: Link | None,
    result: bool,
    at: float | None = None,
    detail: str | None = None,
    out: bool = False,
) -> Entry:
    return Entry(
        id=REVIEWED + call.id,
        kind="did",
        at=call.created_at if at is None else at,
        text=text,
        detail=detail,
        origin=origin,
        link=link,
        out=out,
        by=_by(call.let_go),
        went_without_card=result,
        task_id=call.task_id,
    )


def _by(let_go: LetGo) -> By:
    return By("rule", let_go.rule) if let_go.by == "rule" else By(let_go.by)


def _undecided(let_go: LetGo) -> bool:
    """Whether it went with no card of its own: Auto Review, a rule or an Allow once earlier in
    the turn let it go, not the user's Allow on its card."""
    return let_go.by != "yes"


def _host(url: str | None) -> str | None:
    return urlsplit(url).hostname if url else None


def _and(words: list[str]) -> str:
    """ "a", "a and b", "a, b and c"."""
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
