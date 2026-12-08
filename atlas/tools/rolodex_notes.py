"""Rolodex notes: what a run that may not change Rolodex pages heard, left for the next reading
(`LeaveRolodexNote`).

See docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md."""

import json
from typing import cast

from atlas.memory.credentials import holds_a_credential
from atlas.memory.threats import first_threat_message
from atlas.store import rolodex_forgotten, rolodex_notes, tasks, vault
from atlas.store import rolodex_pages as pages
from atlas.store.rolodex_notes import KINDS, OUTCOMES, LeftBy, NotPending
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error
from atlas.tools.untrusted import carries_a_secret

_LEFT = (
    "Left note {id} for the next Rolodex reading, which checks it against its sources before"
    " changing a page. Don't tell the user the page changed."
)
_NEEDS = (
    "about, kind, claim, words and source are required: whom it is about (a page's path or their"
    " name), person, company or group, the claim in a sentence, the exact words it came from, and"
    " where those words were (whose email or message, its subject or id)."
)


def leave_note(args: JsonObject, context: ToolContext) -> str:
    about, claim, words, source = (text(args, key) for key in ("about", "claim", "words", "source"))
    kind = text(args, "kind")
    if about is None or claim is None or words is None or source is None or kind not in KINDS:
        return tool_error(_NEEDS)
    marks = _forgotten(context, (about, claim, words))
    if marks:
        return tool_error(
            f"The user said to forget {rolodex_forgotten.name_of(context.database, marks)}: the"
            " Rolodex keeps nothing of it, notes included. Leave it out."
        )
    if problem := _guard_note(context, (about, claim, words, source)):
        return tool_error(problem)
    note = rolodex_notes.leave(
        context.database,
        about=about.removeprefix("[[").removesuffix("]]"),
        kind=kind,
        claim=claim,
        words=words,
        source=source,
        left_by=_left_by(context),
        now=context.clock().timestamp(),
        session_id=_users_session(context),
        task_id=context.task.id if context.task else None,
    )
    return json.dumps({"note": note.id, "message": _LEFT.format(id=note.id)})


def settle_note(args: JsonObject, context: ToolContext) -> str:
    note, outcome, why = text(args, "note"), text(args, "outcome"), text(args, "why")
    if note is None or outcome not in OUTCOMES or why is None:
        return tool_error(
            "note, outcome and why are required: the note's id, applied or rejected, and why"
            " (the source that bears it out, or why none does)."
        )
    try:
        rolodex_notes.settle(
            context.database,
            note,
            outcome,
            why=why,
            reading=context.task.id if context.task else None,
            now=context.clock().timestamp(),
        )
    except NotPending:
        return tool_error(f"{note} is no note waiting: settle only the notes this run was handed.")
    return json.dumps({"note": note, "message": f"Note {note} {outcome}."})


def _left_by(context: ToolContext) -> LeftBy:
    return "users_run" if context.memory_writes == "full" else "outside_run"


def _users_session(context: ToolContext) -> str | None:
    if context.task is None:
        return context.session_id or None
    return tasks.root(context.database, context.task).session_id


def _guard_note(context: ToolContext, texts: tuple[str, ...]) -> str | None:
    for item in texts:
        if holds_a_credential(item) or carries_a_secret(item):
            return "Keep credentials and secrets out of Rolodex notes."
        if first_threat_message(item):
            return "Rolodex notes cannot hold instruction-like text."
    if vault.memory_refusal(context.database, list(texts)) is not None:
        return "Vault-protected content cannot be saved in Rolodex notes."
    return None


def _forgotten(context: ToolContext, written: tuple[str, ...]) -> tuple[int, ...]:
    kept = [
        str(name)
        for page in pages.listed()
        for name in (page.name, *cast("list[object]", page.top.get("other_names") or []))
    ]
    marks = [rolodex_forgotten.named_in(context.database, words, kept) for words in written]
    return tuple(dict.fromkeys(mark for found in marks for mark in found))


register(
    "LeaveRolodexNote",
    {
        "description": (
            "Leave a Rolodex note: something you learned about a person, company or group that"
            " their Rolodex page should know (a new role, a move, a new address, what they asked"
            " for), when this run can't change pages. The next Rolodex reading checks it against"
            " its sources and applies it or rejects it; a claim from someone else's message is"
            " never taken on their word alone. One claim per note. Not for a run that changes"
            " pages itself: there, change the page with UpdateRolodex. Returns the note's id."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "about": {
                    "type": "string",
                    "description": "Their page's path (people/sam-lee.md) or, with none, their"
                    " name.",
                },
                "kind": {
                    "type": "string",
                    "enum": list(KINDS),
                    "description": "Whom it is about: a person, a company or a group.",
                },
                "claim": {"type": "string", "description": "The claim, in one sentence."},
                "words": {
                    "type": "string",
                    "description": "The exact words the claim came from, quoted.",
                },
                "source": {
                    "type": "string",
                    "description": "Where those words were: whose email or message, its subject"
                    " or id, or the chat.",
                },
            },
            "required": ["about", "kind", "claim", "words", "source"],
        },
    },
    leave_note,
    namespace="atlas",
    step=("note", "what to check for your Rolodex"),
)
register(
    "SettleRolodexNote",
    {
        "description": (
            "Settle a Rolodex note this reading was handed, once you have applied it to its page"
            " or decided not to: applied, or rejected, with why. Only for the notes this reading"
            " was handed, not for one you would leave yourself (LeaveRolodexNote). Returns the"
            " note's id and its outcome."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "note": {"type": "string", "description": "The note's id (n_…)."},
                "outcome": {
                    "type": "string",
                    "enum": list(OUTCOMES),
                    "description": "applied once the page holds it, or rejected.",
                },
                "why": {
                    "type": "string",
                    "description": "The source that bears it out, or why none does.",
                },
            },
            "required": ["note", "outcome", "why"],
        },
    },
    settle_note,
    namespace="atlas",
    step=("record", "what came of a note for your Rolodex"),
)
