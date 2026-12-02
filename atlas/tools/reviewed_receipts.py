"""The receipt of each call Auto Review checks as it runs (`Effects.auto_review`, `AsItRuns`:
an action or command on the cloud computer that could commit something, a Subagent launched or
steered, a routine or trigger saved, a saved routine resumed or run now, a skill saved), kept by
dispatch once the call ran (`store.reviewed_calls`), with what `auto_review_gate.as_it_runs` said
let it go: the reviewer's ALLOW, on the first of the user's
Allow automatically rules it applied or on its own; the user's Allow on this exact call's Auto
Review card; or their Allow once on a call of its kind earlier in the turn. A call nothing checked,
or that failed, keeps none."""

import logging
import sqlite3
from typing import cast

from atlas.skills import catalog
from atlas.store import reviewed_calls, routines
from atlas.store.reviewed_calls import LetGo
from atlas.tools.registry import JsonObject, ToolContext, parse_arguments

logger = logging.getLogger(__name__)

# The longest a Subagent's job or a routine's words run on its receipt.
_ABOUT_CHARS = 120


def record(
    name: str,
    arguments: JsonObject,
    output: str,
    context: ToolContext,
    let_go: LetGo,
) -> None:
    """Keep the receipt of the call `name` that just ran with `output`, let go by `let_go`."""
    task = context.task
    if task is None:
        return
    result = parse_arguments(output)
    if result is None or "error" in result or "approval_id" in result:
        return
    url = result.get("url")
    try:
        reviewed_calls.record(
            context.database,
            session_id=context.session_id,
            task_id=task.id,
            tool=_kind(name, arguments),
            about=_about(name, arguments, context),
            url=url if isinstance(url, str) else None,
            let_go=let_go,
            now=context.clock().timestamp(),
        )
    except sqlite3.Error:
        # The call already ran: a receipt that couldn't be kept never turns it into a failure.
        logger.exception("Could not keep the receipt of %s", name)


def _kind(name: str, arguments: JsonObject) -> str:
    """What the receipt records as its call: the tool, and for a routine set going again which
    way (`UpdateRoutine:create`, `UpdateRoutine:update`, `UpdateRoutine:resume`,
    `UpdateRoutine:run`), so What Atlas
    did can say it."""
    if name in {"UpdateRoutine", "routine_manage"}:
        return f"{name}:{arguments.get('action')}"
    return name


def _about(name: str, arguments: JsonObject, context: ToolContext) -> str | None:
    """What the call was about, in its own words: a routine's name, a skill's, a Subagent's title
    or the words it was steered with."""
    if name == "routine_schedule" or (
        name == "UpdateRoutine" and arguments.get("action") == "create"
    ):
        said = arguments.get("name") or arguments.get("prompt")
    elif name in {"UpdateRoutine", "routine_manage"}:
        routine = routines.find(
            context.database, str(arguments.get("id") or arguments.get("routine_id") or "")
        )
        said = routine.name if routine else None
    elif name == "Task":
        said = arguments.get("description") or arguments.get("prompt")
    elif name == "MessageSubagent":
        said = arguments.get("message")
    elif name == "UpdateSkill":
        said = _skill_name(arguments)
    else:
        return None
    if not isinstance(said, str) or not said.strip():
        return None
    words = " ".join(said.split())
    return words if len(words) <= _ABOUT_CHARS else words[: _ABOUT_CHARS - 1].rstrip() + "…"


def _skill_name(arguments: JsonObject) -> str | None:
    if isinstance(arguments.get("name"), str):
        return str(arguments["name"])
    files: object = arguments.get("files")
    skill: object = cast(JsonObject, files).get("SKILL.md") if isinstance(files, dict) else None
    if not isinstance(skill, str):
        return None
    try:
        named: object = catalog.parse(skill).get("name")
    except ValueError:
        return None
    return named if isinstance(named, str) else None
