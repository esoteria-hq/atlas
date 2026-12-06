"""The user's chats as their chat list shows them, and the chats their search finds there, each with
a snippet of its best matching message. The chats and messages are `sessions`'."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.store import next_checks
from atlas.store.approvals import proposed_by
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.search import SnippetPart, snippet_parts
from atlas.store.sessions import NOT_HIDDEN, REPS_CHAT, SHOWN, preview
from atlas.work_areas import WorkArea


@dataclass(frozen=True)
class SessionListEntry:
    id: str
    # Empty until the session has a title.
    title: str
    preview: str
    last_activity_at: float
    # When Atlas last said something there: a message it sent, or its words with no call still
    # to make, but a Comeback's words unless sent; None before. A reply newer than the user's
    # last look turns the chat bold in their list.
    last_reply_at: float | None
    # The work area it was started from; None for none.
    area: WorkArea | None = None
    # The starter it was started with (its id); None for none.
    starter: str | None = None


# Chat sessions as the user's list shows them: id, title, first shown user message (never a hidden
# wake's words for the model, which start a chat Atlas began itself), last activity,
# and when Atlas last said something: a message SendToUser sent (its result says `sent`), the way
# Atlas talks (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md), or words it ended on,
# but a Comeback's words unless sent (`_REPLY`). A step that still calls another tool is work under
# way, not a reply.
_SAID = (
    "(role = 'assistant' AND tool_calls IS NULL AND content <> '')"
    f" OR (role = 'tool' AND tool_name = '{SEND_TO_USER}' AND json_valid(content)"
    " AND json_extract(content, '$.sent') = 1)"
)
# A message the user was shown: one SendToUser sent, or words a run ended on that were sent for
# it (a Comeback's words alone stay private).
_SENT = (
    f"(role = 'tool' AND tool_name = '{SEND_TO_USER}' AND json_valid(content)"
    " AND json_extract(content, '$.sent') = 1)"
    " OR (role = 'assistant' AND json_extract(chat_display_metadata, '$.sent') = 1)"
)
# The Comebacks in the user's chats, at any status. Found once for the whole list, as the
# Comebacks' own inbox rows find them: few, where a chat has hundreds of messages.
_COMEBACKS = (
    "comebacks(id, session_id) AS MATERIALIZED (SELECT t.id, t.session_id"
    f" FROM proactive_observations o JOIN tasks t ON t.id = o.task_id"
    f" WHERE o.source = '{next_checks.SOURCE}' AND t.trigger = 'chat')"
)
# The Comebacks that have shown the user nothing, at any status (waiting for a place, running,
# ended or let go): no message they sent and no card of theirs in play. A Comeback's turn moves
# its chat only by what it shows; its hidden wake and private steps are no activity of the chat's.
_QUIET = (
    "quiet(id, session_id) AS MATERIALIZED (SELECT id, session_id FROM comebacks"
    f" WHERE NOT {proposed_by('comebacks.id')} AND NOT EXISTS"
    f" (SELECT 1 FROM messages said WHERE said.task_id = comebacks.id AND ({_SENT})))"
)
_WITH = f"WITH {_COMEBACKS}, {_QUIET}"
# When the chat was last active: its newest message but a quiet Comeback's; the stored last
# activity for a chat with none.
_ACTIVE = (
    "CASE WHEN EXISTS (SELECT 1 FROM quiet WHERE quiet.session_id = sessions.id)"
    " THEN COALESCE((SELECT MAX(created_at) FROM messages WHERE session_id = sessions.id"
    " AND (task_id IS NULL OR task_id NOT IN (SELECT id FROM quiet))), last_activity_at)"
    " ELSE last_activity_at END"
)


def _last(said: str) -> str:
    """When the chat's newest shown message that is `said` was stored, NULL before any."""
    return (
        f"(SELECT created_at FROM messages WHERE session_id = sessions.id AND ({said})"
        f" AND {SHOWN} ORDER BY id DESC LIMIT 1)"
    )


# A reply of Atlas's: what it said, but a Comeback's words only when sent, so a Comeback's
# private words never turn the chat bold with nothing new to see.
_REPLY = (
    f"({_SAID}) AND (task_id IS NULL OR task_id NOT IN (SELECT id FROM comebacks) OR ({_SENT}))"
)
# When Atlas last replied in the chat. Only a chat with a Comeback reads past a Comeback's words:
# the list is read every second, and most chats have none.
_REPLIED = (
    "CASE WHEN EXISTS (SELECT 1 FROM comebacks WHERE comebacks.session_id = sessions.id)"
    f" THEN {_last(_REPLY)} ELSE {_last(_SAID)} END"
)


def _columns(active: str) -> str:
    """A listed chat's columns, its last activity read as `active`."""
    return (
        "sessions.id, COALESCE(title, ''), COALESCE((SELECT content FROM messages"
        f" WHERE session_id = sessions.id AND role = 'user' AND {SHOWN} AND {NOT_HIDDEN}"
        f" ORDER BY id LIMIT 1), ''), {active}, {_REPLIED}, sessions.area, sessions.starter"
    )


_LISTED = f"{_WITH} SELECT {_columns(_ACTIVE)} FROM sessions WHERE {REPS_CHAT}"
# The newest chats first, their other columns read only for those listed: the list is looked
# at every second (`api.page_changes`), and on a profile with hundreds of chats reading every
# chat's first message and last reply before ordering them took most of the look.
_NEWEST = (
    f"{_WITH}, newest(id, active, at) AS MATERIALIZED (SELECT id, {_ACTIVE}, rowid"
    f" FROM sessions WHERE {REPS_CHAT} ORDER BY 2 DESC, 3 DESC LIMIT ?)"
    f" SELECT {_columns('newest.active')} FROM newest JOIN sessions ON sessions.id = newest.id"
    " ORDER BY newest.active DESC, newest.at DESC"
)


def list_chat_sessions(connection: sqlite3.Connection, *, limit: int) -> list[SessionListEntry]:
    """The user's chat sessions, most recently active first (a Comeback that showed nothing is
    no activity), each previewing its first message, with when Atlas last replied there (but a
    Comeback's words unless sent).

    A session is listed once its first message is stored; other sources never are.
    """
    return [_listed(row) for row in connection.execute(_NEWEST, (limit,)).fetchall()]


def _listed(
    row: tuple[str, str, str, float, float | None, WorkArea | None, str | None],
) -> SessionListEntry:
    session_id, title, first, last_activity_at, last_reply_at, area, starter = row
    return SessionListEntry(
        session_id, title, preview(first), last_activity_at, last_reply_at, area, starter
    )


@dataclass(frozen=True)
class SessionSearchHit:
    """A chat session the user's search found, with a snippet of its best matching message."""

    id: str
    title: str
    preview: str
    last_activity_at: float
    last_reply_at: float | None
    snippet: Sequence[SnippetPart]


def search_chat_sessions(
    connection: sqlite3.Connection, query: str, *, limit: int
) -> list[SessionSearchHit]:
    """The user's chats matching public words, best match first, one snippet per session."""
    from atlas.store.chat_search import matching_chats

    snippets = matching_chats(
        connection, query, limit=limit, visible_chats=f"{REPS_CHAT} AND {SHOWN}"
    )
    if not snippets:
        return []
    marks = ", ".join("?" for _ in snippets)
    rows = connection.execute(_LISTED + f" AND id IN ({marks})", tuple(snippets)).fetchall()
    entries = {entry.id: entry for entry in map(_listed, rows)}
    return [
        SessionSearchHit(
            session_id,
            entries[session_id].title,
            entries[session_id].preview,
            entries[session_id].last_activity_at,
            entries[session_id].last_reply_at,
            snippet_parts(snippet),
        )
        for session_id, snippet in snippets.items()
    ]
