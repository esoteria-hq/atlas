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
from atlas.store.search import match_expression
from atlas.store.sessions import Role, Source, ToolCall, model_task_context, preview

# The messages the user sees (`sessions.SHOWN`), for queries that name messages `m`.
_SHOWN = "((m.active = 1 OR m.compacted = 1) AND m.summary = 0)"
_MESSAGE = "m.id, m.role, m.content, m.created_at, m.tool_calls, m.tool_name"

# messages_fts's columns, in order, each with its bm25 weight: a word in the title counts less.
_COLUMNS = {"content": 1.0, "tool_name": 1.0, "tool_calls": 1.0, "title": 0.2}
_WEIGHTS = ", ".join(str(weight) for weight in _COLUMNS.values())
# A column filter for what the message itself holds: every column but its chat's title.
_MESSAGE_COLUMNS = "{" + " ".join(name for name in _COLUMNS if name != "title") + "}"


def _snippet_of(column: str | None) -> str:
    """The snippet of one column, or of the best one (None)."""
    index = -1 if column is None else list(_COLUMNS).index(column)
    return f"snippet(messages_fts, {index}, '>>>', '<<<', '...', 40)"


# FTS5 says only through snippet(-1) which column matched best, so a best snippet equal to the
# title's came from the title (shown with each match anyway). Then the message's own words show,
# those it holds of the search marked: its content, else its calls, else its tool's name.
_SNIPPET = (
    f"CASE WHEN {_snippet_of(None)} = {_snippet_of('title')} THEN coalesce("
    f"nullif({_snippet_of('content')}, ''), nullif({_snippet_of('tool_calls')}, ''),"
    f" {_snippet_of('tool_name')}) ELSE {_snippet_of(None)} END"
)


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
    query: str,
    *,
    roles: Sequence[Role],
    leave_out: str,
    limit: int,
) -> list[MessageMatch]:
    """Each session's best message of `roles` matching the model's search (`match_expression`)
    in any indexed column, their chat's title among them, in every session of every source; in
    `leave_out` only those compression compacted, which have left its live context (Hermes). NOT
    leaves out only messages whose own words hold what follows it, never a chat by its title. A
    message holding every word comes before one found only with its title's help, each best match
    first, so a long chat found by its title takes one place, not all. A chat found only by its
    title is shown by a message with words of its own before a bare tool call, which would
    otherwise win for being short. A message with no words of its own (an empty reply) is never a
    match. Snippets mark matches `>>>like<<<` and always show the message, never only its title.
    Empty when the query has no words.

    The snippets need the index matched once more; CROSS JOIN keeps that one scan of the index
    first, where SQLite would otherwise run the whole match again for each chat's best message."""
    expression = match_expression(query, not_within=_MESSAGE_COLUMNS)
    if not expression:
        return []
    marks = ", ".join("?" for _ in roles)
    rows = _visible(
        connection,
        f"SELECT best.id, best.role, {_SNIPPET}, s.id, s.source, s.title, s.started_at"
        " FROM messages_fts CROSS JOIN ("
        " SELECT m.id, m.role, m.session_id, ranked.title_only, ranked.score,"
        " row_number() OVER (PARTITION BY m.session_id ORDER BY ranked.title_only,"
        " ranked.title_only AND m.content = '', ranked.score) AS nth"
        " FROM (SELECT rowid AS id, rowid NOT IN"
        " (SELECT rowid FROM messages_fts WHERE messages_fts MATCH ?) AS title_only,"
        f" bm25(messages_fts, {_WEIGHTS}) AS score FROM messages_fts WHERE messages_fts MATCH ?)"
        " AS ranked JOIN messages m ON m.id = ranked.id"
        f" WHERE {_SHOWN} AND m.role IN ({marks})"
        " AND (m.content != '' OR m.tool_calls IS NOT NULL OR m.tool_name IS NOT NULL)"
        " AND (m.session_id != ? OR m.compacted = 1)"
        ") AS best ON best.id = messages_fts.rowid JOIN sessions s ON s.id = best.session_id"
        " WHERE messages_fts MATCH ? AND best.nth = 1"
        " ORDER BY best.title_only, best.score LIMIT ?",
        (
            f"{_MESSAGE_COLUMNS} : ({expression})",
            expression,
            *roles,
            leave_out,
            expression,
            limit,
        ),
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
