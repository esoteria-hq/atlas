"""The Coordinator's decisions on the reports its first message numbered
(docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md): `ShowReport` puts a
report's card in front of the user, as drafted or reworded under the card checks, and
`DropReport` keeps it from them, with a reason only Admins read."""

import json
import re
import sqlite3
from typing import cast

from atlas.store import (
    approvals,
    card_headings,
    coordinator_reports,
    execution_cards,
    notifications,
    routine_stuck,
    routines,
    run_outcomes,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import COORDINATOR_REPORTS
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

# What a card's own words never name (its Card words): the machinery behind it, or an id. Not
# "coordinator" or "report", which are also people's jobs and documents.
_MACHINERY = re.compile(
    r"\b(?:subagents?|routinerun|openitemcheck|tool calls?|task[_ ]id|run_id)\b"
    r"|\b[0-9a-f]{16,}\b",
    re.IGNORECASE,
)
# A Markdown heading or list mark opening a line: card text is sentences, not a layout.
_LAYOUT = re.compile(r"^\s*(?:#{1,6}\s|[-*+]\s|\d+[.)]\s)", re.MULTILINE)


def card_words_problem(text: str, your_move: str, source: str) -> str | None:
    """Why the Coordinator's words for a card's text or next move can't go on it (its Card words),
    or None: Atlas's machinery or an id named, a figure the report never wrote, text laid out as
    headings or a list, or a next move longer than one line."""
    for part, words in (("text", text), ("your_move", your_move)):
        if _MACHINERY.search(words):
            return (
                f"The card's {part} names Atlas's machinery or an id; say it in the user's terms."
            )
        if unwritten := card_headings.unwritten_dollars(words, source):
            return (
                f"The card's {part} gives {', '.join(unwritten)}, which the report never writes; "
                "use only its figures."
            )
    if _LAYOUT.search(text):
        return "The card's text is one to three sentences, with no headings or list marks."
    if "\n" in your_move.strip() or len(your_move) > 300:
        return "The card's your_move is one sentence on one line."
    return None


_REPORT: JsonObject = {
    "type": "integer",
    "minimum": 1,
    "description": "The report's number in your first message.",
}

SHOW: JsonObject = {
    "description": (
        "Show a report's card to the user. Leave title, text and your_move out to show it as "
        "drafted; give any of them to reword it, following Card words: a part that names "
        "Atlas's machinery or an id, a figure the report never writes, text laid out as headings "
        "or a list, or a next move longer than one line is refused. Not for one with nothing new "
        "(DropReport). Returns the report's number, shown."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "report": _REPORT,
            "title": {
                "type": "string",
                "minLength": 1,
                "maxLength": 120,
                "description": (
                    "A new heading: the person or thing first, then what it's about, one clause."
                ),
            },
            "text": {
                "type": "string",
                "minLength": 1,
                "maxLength": 4000,
                "description": (
                    "New words: what happened, then what was done or prepared, in one to three "
                    "plain sentences."
                ),
            },
            "your_move": {
                "type": "string",
                "maxLength": 600,
                "description": (
                    "One sentence: what the user can do next, and what it lets happen."
                ),
            },
        },
        "required": ["report"],
        "additionalProperties": False,
    },
}

STUCK: JsonObject = {
    "description": (
        "Confirm that a stuck or failed report's work needs the user. A routine the user set up "
        "pauses and shows as stuck on Routines, with its reason and its fix, until the user fixes "
        "it; Atlas's own check puts its stuck card in front of the user. Only for one you couldn't "
        "get past yourself; drop one that will pass on its own, or Atlas's own one whose fix isn't "
        "worth the user's time. Not for an answered report (RewriteReportRoutine). Returns the "
        "report's number, marked stuck."
    ),
    "parameters": {
        "type": "object",
        "properties": {"report": _REPORT},
        "required": ["report"],
        "additionalProperties": False,
    },
}

REWRITE: JsonObject = {
    "description": (
        "Write the user's answer into an answered report's routine: its whole instruction, as "
        "it was with the answer in its place, so the routine never asks again. It then runs once. "
        "Not for a report that needs no answer (ShowReport). Returns the report's number, "
        "written."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "report": _REPORT,
            "instruction": {
                "type": "string",
                "minLength": 1,
                "maxLength": 8000,
                "description": (
                    "Required. The routine's whole instruction, with "
                    "the user's answer in its place."
                ),
            },
        },
        "required": ["report", "instruction"],
        "additionalProperties": False,
    },
}

DROP: JsonObject = {
    "description": (
        "Keep a report's card from the user: it says nothing new, repeats what they have, or "
        "isn't worth their time. The user is never told; the reason is kept for the record. Not "
        "for one that needs the user's fix (MarkReportStuck). Returns the report's number, "
        "dropped."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "report": _REPORT,
            "reason": {
                "type": "string",
                "minLength": 1,
                "maxLength": 600,
                "description": ("Required. Why the user needn't see it, kept for the record."),
            },
        },
        "required": ["report", "reason"],
        "additionalProperties": False,
    },
}


def coordinator_show(args: JsonObject, context: ToolContext) -> str:
    found = _report(args, context)
    if isinstance(found, str):
        return tool_error(found)
    card = execution_cards.find(context.database, found.task_id)
    if card is None:
        return tool_error("That report has no card to show.")
    title = card.title
    if "title" in args:
        checked = card_headings.checked(args["title"], _source(context.database, card))
        if checked is None:
            return tool_error(
                f"The heading can't go on the card: at most {card_headings.MOST_CHARS} "
                "characters in the user's terms, with no address, link or id, not starting with "
                "Atlas, and only figures the report writes. Leave title out to keep the drafted "
                "one."
            )
        title = checked
    if problem := card_words_problem(
        str(args.get("text") or ""),
        str(args.get("your_move") or ""),
        _source(context.database, card),
    ):
        return tool_error(f"{problem} Leave a part out to keep it as drafted.")
    now = context.clock().timestamp()
    with transaction(context.database):
        if {"title", "text", "your_move"} & args.keys():
            context.database.execute(
                "UPDATE execution_cards SET title=?,communication=?,your_move=? WHERE task_id=?",
                (
                    title,
                    cast(str, args.get("text") or card.communication or ""),
                    cast(str, args.get("your_move", card.your_move)).strip(),
                    card.task_id,
                ),
            )
        coordinator_reports.decide(context.database, found.task_id, "show", "", now)
        notifications.shown(context.database, found.task_id, now)
        run_outcomes.redecided(context.database, found.task_id, now=now)
    return json.dumps({"shown": found.number})


def coordinator_stuck(args: JsonObject, context: ToolContext) -> str:
    found = _report(args, context)
    if isinstance(found, str):
        return tool_error(found)
    if found.status not in COORDINATOR_REPORTS.group("blocked"):
        return tool_error(f"Report {found.number} isn't stuck; show or drop it.")
    now = context.clock().timestamp()
    with transaction(context.database):
        confirm_stuck(context.database, found.task_id, now)
    return json.dumps({"stuck": found.number})


def confirm_stuck(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """In the caller's transaction: the stuck report's routine is stuck until the user fixes it;
    Atlas's own work (an Open item's check) raises its stuck card on Approvals instead."""
    card = execution_cards.find(database, task_id)
    if card is not None and card.origin_kind == "check":
        coordinator_reports.decide(database, task_id, "show", "", now)
        notifications.shown(database, task_id, now)
        run_outcomes.redecided(database, task_id, now=now)
        return
    blocker = coordinator_reports.blocker(database, task_id)
    routine = routines.of_task(database, task_id)
    coordinator_reports.decide(database, task_id, "stuck", "", now)
    if blocker is not None and routine is not None:
        routine_stuck.stick(database, routine.id, task_id, blocker, now)
    run_outcomes.redecided(database, task_id, now=now)


def coordinator_rewrite(args: JsonObject, context: ToolContext) -> str:
    found = _report(args, context)
    if isinstance(found, str):
        return tool_error(found)
    if found.status != "answered":
        return tool_error(f"Report {found.number} isn't an answer to write in.")
    instruction = str(args.get("instruction") or "").strip()
    if not instruction:
        return tool_error("Write the routine's whole instruction, with the answer in it.")
    now = context.clock().timestamp()
    with transaction(context.database):
        write_answer(context.database, found.task_id, instruction, now)
    return json.dumps({"written": found.number})


def write_answer(
    database: sqlite3.Connection, task_id: str, instruction: str | None, now: float
) -> None:
    """In the caller's transaction: the answered report's routine reads `instruction` from now
    on (None: its own with the question and answer added), is no longer stuck and runs once."""
    routine = routines.of_task(database, task_id)
    asked = coordinator_reports.answer_of(database, task_id)
    coordinator_reports.decide(database, task_id, "stuck", "", now)
    if routine is None or asked is None:
        return
    written = instruction or f"{routine.instruction.rstrip()}\n{asked[0]} {asked[1]}"
    database.execute(
        "UPDATE routines SET instruction=?,revision=revision+1 WHERE id=?", (written, routine.id)
    )
    routine_stuck.fixed(database, routine.id, now)


def coordinator_drop(args: JsonObject, context: ToolContext) -> str:
    found = _report(args, context)
    if isinstance(found, str):
        return tool_error(found)
    reason = str(args.get("reason") or "").strip()
    if not reason:
        return tool_error("Say in a sentence why the user shouldn't see it.")
    now = context.clock().timestamp()
    with transaction(context.database):
        coordinator_reports.decide(context.database, found.task_id, "drop", reason, now)
        _withdraw(context.database, found.task_id, reason, now)
        run_outcomes.redecided(context.database, found.task_id, now=now)
    return json.dumps({"dropped": found.number})


def _withdraw(database: sqlite3.Connection, task_id: str, reason: str, now: float) -> None:
    """In the caller's transaction: work still waiting on the user's yes for a draft the
    Coordinator dropped ends there, its drafts set aside and nothing sent."""
    task = tasks.find(database, task_id)
    if task is None or task.status != "waiting":
        return
    for card_id in execution_cards.reviews(database, task_id):
        approvals.dismiss(database, card_id, now=now, problem=reason)
    tasks.stop(database, task_id, now=now, cancel_routines=False)


def _report(args: JsonObject, context: ToolContext) -> coordinator_reports.Report | str:
    number = args.get("report")
    if context.task is None or not isinstance(number, int):
        return "Name a report by its number in your first message."
    found = coordinator_reports.claimed(context.database, context.task.id, number)
    if found is None:
        return f"Report {number} isn't one of yours still waiting for a decision."
    return found


def _source(database: sqlite3.Connection, card: execution_cards.Card) -> str:
    """Everything the card came from as words, where a figure its heading names must be."""
    row = database.execute("SELECT result FROM tasks WHERE id=?", (card.task_id,)).fetchone()
    return "\n".join([card.title, card.communication or "", card.your_move, row[0] if row else ""])


register(
    "ShowReport", SHOW, coordinator_show, namespace="atlas", step=("prepare", "a card for you")
)
register(
    "MarkReportStuck",
    STUCK,
    coordinator_stuck,
    namespace="atlas",
    step=("note", "a routine that needs you"),
)
register(
    "RewriteReportRoutine",
    REWRITE,
    coordinator_rewrite,
    namespace="atlas",
    step=("update", "a routine with your answer"),
)
register("DropReport", DROP, coordinator_drop, namespace="atlas", step=("keep", "a card back"))
