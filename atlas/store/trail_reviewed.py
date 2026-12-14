"""The Trail's receipts of the calls Auto Review checked as they ran (`store.reviewed_calls`),
worded for What Atlas did with what let each go."""

import sqlite3
from dataclasses import replace
from itertools import groupby
from urllib.parse import urlsplit

from atlas import files_computer
from atlas.store import reviewed_calls
from atlas.store.reviewed_calls import (
    COMMAND_TOOLS,
    DELETE_TOOL,
    LetGo,
    ReviewedCall,
    on_the_cloud_computer,
)
from atlas.store.skill_review import shown_name
from atlas.store.trail import By, Entry, Link, link_of_session, links, root_sessions
from atlas.tool_names import current_name

REVIEWED = "reviewed:"

_CLOUD_COMPUTER = "the cloud computer"
_ASKED_IN = frozenset({"chat", "compose"})
_WORKING_STEPS = COMMAND_TOOLS | {DELETE_TOOL, "OpenUrl"}
_ROUTINE_STARTED = {
    "UpdateRoutine:update": "Updated",
    "UpdateRoutine:resume": "Resumed",
    "UpdateRoutine:run": "Ran",
    "routine_manage:resume": "Resumed",
    "routine_manage:run_now": "Ran",
}
_ON_YOUR_COMPUTER = "users_computer"
# Done in an app on the user's own computer, said "on your Mac", "PC" or "computer" as it is read.
_IN_AN_APP = {
    "ClickInComputerApp": "Clicked in an app",
    "DragInComputerApp": "Dragged in an app",
    "PerformComputerAppAction": "Worked in an app",
    "PressKeyInComputerApp": "Pressed a key in an app",
    "SetComputerAppValue": "Filled in a field in an app",
    "TypeInComputerApp": "Typed in an app",
    "ClickComputerScreen": "Clicked on your screen",
    "DragComputerScreen": "Dragged on your screen",
    "PressKeyOnComputerScreen": "Pressed a key on your screen",
    "TypeOnComputerScreen": "Typed on your screen",
}
_DID: dict[str, tuple[str, str]] = {
    "RunComputerCommand": ("Ran a command on your computer", _ON_YOUR_COMPUTER),
    "WebFetch": ("Read a web page", "web"),
    "WebSearch": ("Searched the web", "web"),
    "EnterSignInCode": ("Used a sign-in code or link from your inbox", "sign_in"),
    "UsePasswordManager": ("Used your password manager", "sign_in"),
    "SaveVaultEntry": ("Saved details to your Vault", "vault"),
    "EditVaultEntry": ("Updated an entry in your Vault", "vault"),
    "UpdateStandingChecks": ("Added a standing check", "standing_check"),
    "ManagePlaybook": ("Updated a playbook", "routine_saved"),
}
_ANY_CALL = ("Worked on your ask", "reviewed")


def receipts(database: sqlite3.Connection) -> list[Entry]:
    """Each receipt, as of its latest call."""
    calls = reviewed_calls.every(database)
    if not calls:
        return []
    sources = dict(database.execute("SELECT id, source FROM sessions").fetchall())
    pages = links(database)
    roots = root_sessions(database)
    entries: list[Entry] = []
    acting = [call for call in calls if _acts_on_a_site_or_app(call.tool)]
    for _, grouped in groupby(
        sorted(acting, key=lambda call: (call.task_id, call.created_at)),
        key=lambda call: (call.task_id, call.let_go),
    ):
        run = list(grouped)
        first = run[0]
        root_session = roots.get(first.task_id, first.session_id)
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
                link=link_of_session(pages, sources.get(root_session), root_session),
                session_id=root_session,
                asked=sources.get(root_session) in _ASKED_IN,
            )
        )
    for call in calls:
        if on_the_cloud_computer(call.tool) or current_name(call.tool) == "CodingAgent":
            continue
        root_session = roots.get(call.task_id, call.session_id)
        link = link_of_session(pages, sources.get(root_session), root_session)
        asked = sources.get(root_session) in _ASKED_IN
        recorded = _recorded(call.tool)
        if recorded in {"UpdateRoutine:create", "routine_schedule"}:
            text = f"Saved the routine “{call.about}”" if call.about else "Saved a routine"
            entry = _entry(
                call,
                text=text,
                origin="routine_saved",
                link=Link("routines"),
                session_id=root_session,
                asked=asked,
            )
        elif recorded in _ROUTINE_STARTED:
            done = _ROUTINE_STARTED[recorded]
            text = f"{done} the routine “{call.about}”" if call.about else f"{done} a routine"
            entry = _entry(
                call,
                text=text,
                origin="routine_saved",
                link=Link("routines"),
                session_id=root_session,
                asked=asked,
            )
        elif current_name(call.tool) == "UpdateSkill":
            text = (
                f"Learned how to do “{shown_name(call.about)}”"
                if call.about
                else "Learned how to do something new"
            )
            entry = replace(
                _entry(
                    call,
                    text=text,
                    origin="skill_saved",
                    link=link,
                    session_id=root_session,
                    asked=asked,
                ),
                done=True,
            )
        elif current_name(call.tool) == "MessageSubagent":
            # The user never reads "Subagent": the part of the work, in plain words.
            text = (
                f"Gave new direction on “{call.about}”"
                if call.about
                else "Gave new direction on part of the work"
            )
            entry = _entry(
                call,
                text=text,
                origin="subagent",
                link=link,
                session_id=root_session,
                asked=asked,
            )
        elif current_name(call.tool) == "Task":
            text = f"Started on “{call.about}”" if call.about else "Started on part of the work"
            entry = _entry(
                call,
                text=text,
                origin="subagent",
                link=link,
                session_id=root_session,
                asked=asked,
            )
        elif (did := _IN_AN_APP.get(current_name(call.tool))) is not None:
            text = f"{did} on your {files_computer.apps_word()}"
            entry = _entry(
                call,
                text=text,
                origin=_ON_YOUR_COMPUTER,
                link=link,
                session_id=root_session,
                asked=asked,
            )
        else:
            text, origin = _DID.get(current_name(call.tool), _ANY_CALL)
            entry = _entry(
                call,
                text=text,
                origin=origin,
                link=link,
                session_id=root_session,
                asked=asked,
            )
        entries.append(entry)
    return entries


def _acts_on_a_site_or_app(tool: str) -> bool:
    return on_the_cloud_computer(tool) and current_name(tool) not in _WORKING_STEPS


def _recorded(tool: str) -> str:
    name, colon, way = tool.partition(":")
    return current_name(name) + colon + way


def _entry(
    call: ReviewedCall,
    *,
    text: str,
    origin: str,
    link: Link | None,
    session_id: str,
    asked: bool,
    at: float | None = None,
    detail: str | None = None,
) -> Entry:
    return Entry(
        id=REVIEWED + call.id,
        kind="did",
        at=call.created_at if at is None else at,
        text=text,
        detail=detail,
        origin=origin,
        link=link,
        by=_by(call.let_go, asked=asked),
        task_id=call.task_id,
        session_id=session_id,
    )


def _by(let_go: LetGo, *, asked: bool) -> By:
    if let_go.by == "auto_review" and asked:
        return By("asked")
    return By("rule", let_go.rule) if let_go.by == "rule" else By(let_go.by)


def _host(url: str | None) -> str | None:
    return urlsplit(url).hostname if url else None


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"
