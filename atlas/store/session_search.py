"""What `SearchPastChats` and `ReadTranscript` read: messages matching a search in every session
but one (whose compacted messages are searched too), a session's messages, those around one of
them, and the most recent sessions.

Every read is of the messages the rep sees (active, or summarized by compression): those an
edit or regenerate replaced, and compression's own summaries, never come back.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.store.lifecycles import TASKS
from atlas.store.sessions import Role, Source, ToolCall, model_task_context, preview

# The messages the user sees (`sessions.SHOWN`), for queries that name messages `m`.
_SHOWN = "((m.active = 1 OR m.compacted = 1) AND m.summary = 0)"
_MESSAGE = "m.id, m.role, m.content, m.created_at, m.tool_calls, m.tool_name"


@dataclass(frozen=True)
class PastMessage:
    """A stored message as the rep saw it: what they wrote, never the copy sent to the model."""

    id: int
    role: Role
    content: str
    created_at: float
    # Assistant: the calls it made. Tool: the tool whose result this is.
    tool_calls: Sequence[ToolCall] = ()
    tool_name: str | None = None


@dataclass(frozen=True)
class MessageMatch:
    """A message a search matched, with its session and a snippet marking the matches."""

    message_id: int
    role: Role
    snippet: str
    session_id: str
    source: Source
    title: str | None
    started_at: float


@dataclass(frozen=True)
class Window:
    """Messages around an anchor, in order, the anchor included; empty when the anchor isn't
    one of the session's. `before` and `after` count those either side, up to the window: fewer
    means the session ends there."""

    messages: Sequence[PastMessage]
    before: int
    after: int


@dataclass(frozen=True)
class RecentSession:
    """A session as browsing shows it, without its messages."""

    id: str
    source: Source
    # None until the session has a title.
    title: str | None
    started_at: float
    last_activity_at: float
    message_count: int
    # The session's first rep message (`sessions.preview`).
    preview: str


def recent_sessions(
    connection: sqlite3.Connection, *, leave_out: str, limit: int
) -> list[RecentSession]:
    """Sessions of every source but `leave_out`, most recently active first."""
    rows = _visible(
        connection,
        "SELECT s.id, s.source, s.title, s.started_at, s.last_activity_at, s.message_count,"
        " COALESCE((SELECT m.content FROM messages m WHERE m.session_id = s.id"
        f" AND m.role = 'user' AND {_SHOWN} ORDER BY m.id LIMIT 1), '')"
        " FROM sessions s WHERE s.id != ? ORDER BY s.last_activity_at DESC, s.rowid DESC LIMIT ?",
        (leave_out, limit),
    ).fetchall()
    return [
        RecentSession(session_id, source, title, started, last_active, count, preview(first))
        for session_id, source, title, started, last_active, count, first in rows
    ]


def matching_messages(
    connection: sqlite3.Connection,
    expression: str,
    *,
    roles: Sequence[Role],
    leave_out: str,
    limit: int,
) -> list[MessageMatch]:
    """Messages of `roles` matching an FTS5 expression in any indexed column, best match first,
    in every session of every source; in `leave_out` only those compression compacted, which
    have left its live context (Hermes). Snippets mark matches `>>>like<<<`."""
    marks = ", ".join("?" for _ in roles)
    rows = _visible(
        connection,
        "SELECT m.id, m.role, snippet(messages_fts, -1, '>>>', '<<<', '...', 40),"
        " s.id, s.source, s.title, s.started_at"
        " FROM messages_fts JOIN messages m ON m.id = messages_fts.rowid"
        " JOIN sessions s ON s.id = m.session_id"
        f" WHERE messages_fts MATCH ? AND {_SHOWN} AND m.role IN ({marks})"
        " AND (s.id != ? OR m.compacted = 1)"
        " ORDER BY messages_fts.rank LIMIT ?",
        (expression, *roles, leave_out, limit),
    ).fetchall()
    return [MessageMatch(*row) for row in rows]


def is_compacted(connection: sqlite3.Connection, session_id: str, message_id: int) -> bool:
    """Whether the session's message was compacted: summarized, out of its live context."""
    found = connection.execute(
        "SELECT 1 FROM messages WHERE id = ? AND session_id = ? AND compacted = 1",
        (message_id, session_id),
    ).fetchone()
    return found is not None


def session_messages(connection: sqlite3.Connection, session_id: str) -> list[PastMessage]:
    """The session's messages, in order."""
    rows = _visible(
        connection,
        f"SELECT {_MESSAGE} FROM messages m WHERE m.session_id = ? AND {_SHOWN} ORDER BY m.id",
        (session_id,),
    ).fetchall()
    return [_message(row) for row in rows]


def messages_around(
    connection: sqlite3.Connection, session_id: str, message_id: int, *, window: int
) -> Window:
    """Up to `window` messages either side of one message of the session, every role."""
    found = _visible(
        connection,
        f"SELECT 1 FROM messages m WHERE m.id = ? AND m.session_id = ? AND {_SHOWN}",
        (message_id, session_id),
    ).fetchone()
    if found is None:
        return Window((), 0, 0)
    upto = _visible(
        connection,
        f"SELECT {_MESSAGE} FROM messages m WHERE m.session_id = ? AND {_SHOWN} AND m.id <= ?"
        " ORDER BY m.id DESC LIMIT ?",
        (session_id, message_id, window + 1),
    ).fetchall()
    after = _visible(
        connection,
        f"SELECT {_MESSAGE} FROM messages m WHERE m.session_id = ? AND {_SHOWN} AND m.id > ?"
        " ORDER BY m.id LIMIT ?",
        (session_id, message_id, window),
    ).fetchall()
    messages = [_message(row) for row in [*reversed(upto), *after]]
    # `upto` holds the anchor itself.
    return Window(messages, len(upto) - 1, len(after))


def bookends(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    first_id: int,
    last_id: int,
    roles: Sequence[Role],
    count: int,
) -> tuple[list[PastMessage], list[PastMessage]]:
    """The session's first `count` messages before `first_id` and its last `count` after
    `last_id`, of `roles` and with text, each side in order."""
    marks = ", ".join("?" for _ in roles)
    where = f"m.session_id = ? AND {_SHOWN} AND m.role IN ({marks}) AND length(m.content) > 0"
    start = _visible(
        connection,
        f"SELECT {_MESSAGE} FROM messages m WHERE {where} AND m.id < ? ORDER BY m.id LIMIT ?",
        (session_id, *roles, first_id, count),
    ).fetchall()
    end = _visible(
        connection,
        f"SELECT {_MESSAGE} FROM messages m WHERE {where} AND m.id > ? ORDER BY m.id DESC LIMIT ?",
        (session_id, *roles, last_id, count),
    ).fetchall()
    return [_message(row) for row in start], [_message(row) for row in reversed(end)]


def _message(row: tuple[int, Role, str, float, str | None, str | None]) -> PastMessage:
    message_id, role, content, created_at, calls, tool_name = row
    tool_calls = [ToolCall(**call) for call in json.loads(calls)] if calls else []
    return PastMessage(message_id, role, content, created_at, tool_calls, tool_name)


def _visible(connection: sqlite3.Connection, query: str, args: Sequence[object]) -> sqlite3.Cursor:
    task_id = model_task_context.get()
    if task_id is None:
        return connection.execute(query, args)
    query = query.replace("FROM messages m", "FROM visible_messages m").replace(
        "JOIN messages m", "JOIN visible_messages m"
    )
    if " FROM sessions s WHERE s.id != ?" in query:
        query = query.replace(
            " FROM sessions s WHERE s.id != ?",
            " FROM sessions s WHERE EXISTS (SELECT 1 FROM visible_messages m "
            "WHERE m.session_id=s.id) AND s.id != ?",
        )
    prefix = (
        "WITH visible_messages AS (SELECT * FROM messages WHERE task_id IS NULL OR task_id=? "
        "OR task_id IN (SELECT id FROM tasks WHERE message_id<"
        "(SELECT message_id FROM tasks WHERE id=?) "
        f"AND status IN {TASKS.sql('finished')})) "
    )
    return connection.execute(prefix + query, (task_id, task_id, *args))
