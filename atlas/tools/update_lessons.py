"""UpdateLessons: the user's chat reads LESSONS.md, what Atlas noticed from what the user did with
its cards, and takes out or corrects a line at the user's word (.scratch/proactivity-lessons/
spec.md, LESSONS.md). It never adds one: only the weekly Lessons review does. As with memory, only
the user's own words change it (`ToolContext.memory_writes` "full"), so it is offered where
UpdateStandingChecks is offered to the user's own runs (their chat, Compose) and never to work
Atlas started itself, a routine's run or a Subagent."""

import json
import sqlite3
from collections.abc import Callable
from typing import cast

from atlas.memory import lessons
from atlas.memory.lessons import Correct, LessonsRefused, Remove
from atlas.store import rolodex_forgotten
from atlas.store import rolodex_pages as pages
from atlas.tools.registry import Effects, JsonObject, ToolContext, register, tool_error
from atlas.tools.untrusted import carries_a_secret

_NOT_THEIRS = (
    "Only the user's own words change what Atlas learned; work someone else's message or Atlas "
    "itself started can't remove or correct a lesson."
)


def update_lessons(args: JsonObject, context: ToolContext) -> str:
    action = args.get("action")
    line, words = str(args.get("line", "")), str(args.get("words", ""))
    why = str(args.get("why", ""))
    if action in ("remove", "correct") and context.memory_writes != "full":
        return tool_error(_NOT_THEIRS, category="not_permitted", success=False)
    if carries_a_secret(f"{words}\n{why}"):
        return tool_error("Keep credentials out of lessons.")
    try:
        if action == "read":
            found = lessons.read()
        elif action == "remove":
            found = _edit(Remove(line, why), context)
        elif action == "correct":
            found = _edit(Correct(line, words, why), context)
        else:
            return tool_error("Choose read, remove or correct.")
    except LessonsRefused as refused:
        return tool_error(refused.message)
    return json.dumps({"lessons": found.in_words() or "(none yet)"}, ensure_ascii=False)


def _edit(change: Remove | Correct, context: ToolContext) -> lessons.Lessons:
    return lessons.edit(
        [change], by="chat", now=context.clock(), forgotten=forgotten_in(context.database)
    )


def forgotten_in(database: sqlite3.Connection) -> Callable[[str], bool]:
    """Whether words name a topic the user had Atlas forget, which a lesson the user words, in
    chat or on Settings' What Atlas brings you, or puts back with Undo, may not hold."""
    kept = [
        str(name)
        for page in pages.listed()
        for name in (page.name, *cast("list[object]", page.top.get("other_names") or []))
    ]
    return lambda text: bool(rolodex_forgotten.named_in(database, text, kept))


register(
    "UpdateLessons",
    {
        "description": (
            "LESSONS.md: what Atlas noticed from what the user did with the cards it brought "
            "unasked (what they leave alone, what they act on, how they like it brought), each "
            "line with its record. Read it when the user asks what Atlas has learned about what "
            "to bring them. Remove a line, or correct its words, when the user says it is wrong. "
            'Not for what the user says outright about which cards they want ("stop telling me '
            'about CI failures"): save that as a Preference with UpdateMemory instead, which '
            'outranks every lesson; how much you bring in general ("be quieter") is the level, '
            "set with SetWritingFirst. Never adds a line. Returns the "
            "lessons as they now read."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["read", "remove", "correct"],
                    "description": "Required. read the lessons, remove one or correct one.",
                },
                "line": {
                    "type": "string",
                    "maxLength": 300,
                    "description": (
                        "For remove and correct: the lesson's words as read, or a part only that "
                        "line holds."
                    ),
                },
                "words": {
                    "type": "string",
                    "maxLength": lessons.MOST_WORDS,
                    "description": (
                        'For correct: the line\'s new words, one sentence about "the user": what '
                        'the user does, or the kind of card first ("Podcast guest invitations: '
                        'bring them quietly; the user left all five."), never "Bring the user '
                        '...", and "the user" each time, never "they".'
                    ),
                },
                "why": {
                    "type": "string",
                    "maxLength": 300,
                    "description": "For remove and correct: what the user said, in a few words.",
                },
            },
            "required": ["action"],
        },
    },
    update_lessons,
    namespace="atlas",
    step=("update", "what Atlas noticed"),
    # Removing or correcting a line keeps only Atlas's own records.
    effects=Effects(acts=lambda arguments: arguments.get("action") != "read"),
)
