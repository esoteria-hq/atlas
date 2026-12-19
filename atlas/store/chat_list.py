"""The user's chats as their chat list shows them, and the chats their search finds there, each with
a snippet of its best matching message."""

import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.model_settings import Effort
from atlas.store import next_checks
from atlas.store.approvals import proposed_by
from atlas.store.question_steps import SEND_TO_USER
from atlas.store.search import SnippetPart, snippet_parts
from atlas.store.sessions import NOT_HIDDEN, REPS_CHAT, SHOWN, ChatMode, preview
from atlas.work_areas import WorkArea


@dataclass(frozen=True)
class _SessionSummary:
    id: str
    # Empty until the session has a title.
    title: str
    preview: str
    last_activity_at: float
    last_reply_at: float | None
    chat_mode: ChatMode = "teammate"
    teammate_id: str | None = None


@dataclass(frozen=True)
class SessionListEntry(_SessionSummary):
    # The work area it was started from; None for none.
    area: WorkArea | None = None
    # The starter it was started with (its id); None for none.
    starter: str | None = None
    model_override: str | None = None
    effort_override: Effort | None = None


# A SendToUser send counts as said (docs/adr/2026-11-02-atlas-talks-only-through-send-to-user.md).
_SAID = (
    "(role = 'assistant' AND tool_calls IS NULL AND content <> '')"
    f" OR (role = 'tool' AND tool_name = '{SEND_TO_USER}' AND json_valid(content)"
    " AND json_extract(content, '$.sent') = 1)"
)
_SENT = (
    f"(role = 'tool' AND tool_name = '{SEND_TO_USER}' AND json_valid(content)"
    " AND json_extract(content, '$.sent') = 1)"
    " OR (role = 'assistant' AND json_extract(chat_display_metadata, '$.sent') = 1)"
)
_COMEBACKS = (
    "comebacks(id, session_id) AS MATERIALIZED (SELECT t.id, t.session_id"
    f" FROM proactive_observations o JOIN tasks t ON t.id = o.task_id"
    f" WHERE o.source = '{next_checks.SOURCE}' AND t.trigger = 'chat')"
)
_QUIET = (
    "quiet(id, session_id) AS MATERIALIZED (SELECT id, session_id FROM comebacks"
    f" WHERE NOT {proposed_by('comebacks.id')} AND NOT EXISTS"
    f" (SELECT 1 FROM messages said WHERE said.task_id = comebacks.id AND ({_SENT})))"
)
_WITH = f"WITH {_COMEBACKS}, {_QUIET}"
_ACTIVE = (
    "CASE WHEN EXISTS (SELECT 1 FROM quiet WHERE quiet.session_id = sessions.id)"
    " THEN COALESCE((SELECT MAX(created_at) FROM messages WHERE session_id = sessions.id"
    " AND (task_id IS NULL OR task_id NOT IN (SELECT id FROM quiet))), last_activity_at)"
    " ELSE last_activity_at END"
)


def _last(said: str) -> str:
    return (
        f"(SELECT created_at FROM messages WHERE session_id = sessions.id AND ({said})"
        f" AND {SHOWN} ORDER BY id DESC LIMIT 1)"
    )


_REPLY = (
    f"({_SAID}) AND (task_id IS NULL OR task_id NOT IN (SELECT id FROM comebacks) OR ({_SENT}))"
)
_REPLIED = (
    "CASE WHEN EXISTS (SELECT 1 FROM comebacks WHERE comebacks.session_id = sessions.id)"
    f" THEN {_last(_REPLY)} ELSE {_last(_SAID)} END"
)


def _columns(active: str) -> str:
    return (
        "sessions.id, COALESCE(title, ''), COALESCE((SELECT content FROM messages"
        f" WHERE session_id = sessions.id AND role = 'user' AND {SHOWN} AND {NOT_HIDDEN}"
        f" ORDER BY id LIMIT 1), ''), {active}, {_REPLIED}, sessions.area, sessions.starter,"
        " COALESCE(sessions.chat_mode, 'teammate'), sessions.model_override,"
        " sessions.effort_override,"
        " (SELECT id FROM teammates WHERE session_id = sessions.id AND deleted = 0 LIMIT 1)"
    )


_VISIBLE_CHAT = (
    f"{REPS_CHAT} AND (sessions.message_count > 0"
    " OR NOT EXISTS (SELECT 1 FROM teammates t WHERE t.session_id = sessions.id))"
)
_LISTED = f"{_WITH} SELECT {_columns(_ACTIVE)} FROM sessions WHERE {_VISIBLE_CHAT}"
_NEWEST = (
    f"{_WITH}, newest(id, active, at) AS MATERIALIZED (SELECT id, {_ACTIVE}, rowid"
    f" FROM sessions WHERE {_VISIBLE_CHAT} ORDER BY 2 DESC, 3 DESC LIMIT ?)"
    f" SELECT {_columns('newest.active')} FROM newest JOIN sessions ON sessions.id = newest.id"
    " ORDER BY newest.active DESC, newest.at DESC"
)


def list_chat_sessions(connection: sqlite3.Connection, *, limit: int) -> list[SessionListEntry]:
    """The user's chat sessions, most recently active first (a Comeback that showed nothing is
    no activity), each previewing its first message, with when Atlas last replied there. A
    session is listed once its first message is stored."""
    return [_listed(row) for row in connection.execute(_NEWEST, (limit,)).fetchall()]


def _listed(
    row: tuple[
        str,
        str,
        str,
        float,
        float | None,
        WorkArea | None,
        str | None,
        ChatMode,
        str | None,
        Effort | None,
        str | None,
    ],
) -> SessionListEntry:
    (
        session_id,
        title,
        first,
        last_activity_at,
        last_reply_at,
        area,
        starter,
        chat_mode,
        model_override,
        effort_override,
        teammate_id,
    ) = row
    return SessionListEntry(
        id=session_id,
        title=title,
        preview=preview(first),
        last_activity_at=last_activity_at,
        last_reply_at=last_reply_at,
        chat_mode=chat_mode,
        teammate_id=teammate_id,
        area=area,
        starter=starter,
        model_override=model_override,
        effort_override=effort_override,
    )


@dataclass(frozen=True)
class SessionSearchHit(_SessionSummary):
    snippet: Sequence[SnippetPart] = ()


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
            id=session_id,
            title=entries[session_id].title,
            preview=entries[session_id].preview,
            last_activity_at=entries[session_id].last_activity_at,
            last_reply_at=entries[session_id].last_reply_at,
            chat_mode=entries[session_id].chat_mode,
            teammate_id=entries[session_id].teammate_id,
            snippet=snippet_parts(snippet),
        )
        for session_id, snippet in snippets.items()
    ]
