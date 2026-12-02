"""`users_word`: the user's own words, quoted exactly from what they said in this chat, Compose
session or discussion of a card, which a tool takes as the user asking for a change Atlas
wouldn't make on its own: the Rolodex's page tools, and memory keeping what the user said to forget
(docs/adr/2026-10-25-a-forgotten-person-stays-forgotten.md); and whether a Rolodex note holds
the words the user wrote in its run's chat (`in_their_chat`), whose words a reading gives as the
user's word."""

import sqlite3

from atlas.memory.handover import own_words_hold
from atlas.store import rolodex_notes, tasks
from atlas.store.rolodex_notes import Note
from atlas.store.run_kind import DISCUSSIONS
from atlas.store.sessions import SHOWN
from atlas.strict_json import quote_in
from atlas.tools.arguments import text
from atlas.tools.registry import JsonObject, ToolContext

# What the user wrote themselves and the chat still shows: not what Atlas carried into it, nor
# compression's summary (the messages it summarized still count), nor a message they edited away.
_USERS_OWN_WORDS = (
    f"SELECT content FROM messages WHERE session_id = ? AND role = 'user' AND {SHOWN}"
    " AND COALESCE(json_extract(display_metadata, '$.from_atlas'), 0) = 0"
)
# The parameter as `UpdateRolodex` offers it: when the model gives it, and what giving it does.
ROLODEX_PARAMETER: JsonObject = {
    "type": "string",
    "description": (
        "Only when this change is what the user told you in this chat: their own words, quoted"
        " exactly. Required for action forget (their words asking to forget), to change Left out"
        " or labels, and to give a page again to someone the user said to forget. The change is"
        " marked as theirs, so never for what you found at their ask (research, a reading of"
        " their mail): that change is yours. What it adds to a page is marked **You said** with"
        " the day (`**You said** (16 Nov): …`), or the change is refused, and written about"
        ' "the user", never "you". In a Rolodex reading: the words of a Rolodex note from the'
        " user's own words, quoted exactly."
    ),
}


class NotSaid(Exception):
    """users_word given, but the user never said those words in this chat."""


def users_word(args: JsonObject, context: ToolContext) -> str | NotSaid | None:
    """The call's `users_word` once checked against the messages the user wrote in the session,
    case, spacing and punctuation aside; None when the call gives none."""
    said = text(args, "users_word")
    if said is None:
        return None
    if context.task is not None and context.task.toolset == "rolodex_reading":
        return _in_a_note(said, context)
    if context.memory_writes != "full" or not _the_user_speaks_here(context):
        # Only a run the user's own words began has them: their chat, Compose or discussion of a
        # card; a run other people's words began may quote the user's chat, but isn't them asking,
        # a run Atlas started has its brief, and a Subagent its assignment.
        return NotSaid(
            "users_word is only for what the user said in their chat, Compose or discussion of a"
            " card."
        )
    rows = context.database.execute(_USERS_OWN_WORDS, (context.session_id,))
    # The quote must be enough to show something on its own, never a word or a mark.
    if any(quote_in(said, str(row[0])) for row in rows):
        return said
    return NotSaid(
        "users_word must be the user's own words, quoted exactly from what they said in this"
        " chat; nothing they said here matches it."
    )


def _in_a_note(said: str, context: ToolContext) -> str | NotSaid:
    """A reading's `users_word`: the words of a note waiting that holds the user's own word (the
    memory upkeep's, or one a run of theirs left in words they wrote in its chat), which RULES.md
    says it applies as theirs; the reading reads no chat of its own."""
    database = context.database
    for note in rolodex_notes.pending(database):
        theirs = note.left_by == "upkeep" or (
            note.left_by == "users_run" and in_their_chat(database, note)
        )
        if theirs and quote_in(said, note.words):
            return said
    return NotSaid(
        "users_word in a reading is the words of a Rolodex note of the user's own words, quoted"
        " exactly; no note waiting from the user holds them."
    )


def in_their_chat(database: sqlite3.Connection, note: Note) -> bool:
    """Whether a note left by a run the user's own words started holds words the user wrote in
    that run's chat, as `users_word` reads them: the chat of its root task, so a Subagent's note
    is read against the user's chat, never the assignment the parent model wrote it."""
    session = _users_session(database, note)
    if session is None:
        return False
    rows = database.execute(_USERS_OWN_WORDS, (session,))
    return any(own_words_hold(note.words, str(words)) for (words,) in rows)


def _users_session(database: sqlite3.Connection, note: Note) -> str | None:
    """The session the user wrote in: that of the root of the note's run. None when nothing
    says which it is (no session, or a task on the way to the root is gone)."""
    if note.session_id is None:
        return None
    if note.task_id is None:
        task = tasks.first(database, note.session_id)
        if task is None:
            return note.session_id
    else:
        task = tasks.find(database, note.task_id)
    while task is not None and task.parent_id:
        task = tasks.find(database, task.parent_id)
    return task.session_id if task is not None else None


def latest(context: ToolContext) -> str | None:
    """The last message the user wrote in this run's session, where the user speaks: their chat,
    Compose or discussion of a card; None anywhere else or before they wrote."""
    if context.memory_writes != "full" or not _the_user_speaks_here(context):
        return None
    row = context.database.execute(
        f"{_USERS_OWN_WORDS} ORDER BY id DESC LIMIT 1", (context.session_id,)
    ).fetchone()
    return str(row[0]) if row else None


def said_in_full(said: str, context: ToolContext) -> list[str]:
    """The user's own messages in the session that hold the quote `said`, each whole: what a
    quote means is read from all they said around it, since the model picks where it is cut."""
    rows = context.database.execute(_USERS_OWN_WORDS, (context.session_id,))
    return [str(row[0]) for row in rows if quote_in(said, str(row[0]))]


def _the_user_speaks_here(context: ToolContext) -> bool:
    """Whether the run's session is one the user writes in: their chat, Compose, or their
    discussion of a card or a brief (a job by its trigger, told by its toolset)."""
    if context.trigger in {"chat", "compose"}:
        return True
    task = context.task
    return task is not None and task.parent_id is None and task.toolset in DISCUSSIONS
