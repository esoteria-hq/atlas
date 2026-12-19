"""What `SearchPastChats` and `ReadTranscript` read: messages matching a search in every session
but one (whose compacted messages are searched too), a session's messages, those around one of
them, and the most recent sessions."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Required, TypedDict, Unpack

from atlas.store.lifecycles import TASKS
from atlas.store.search import match_expression
from atlas.store.sessions import Role, Source, ToolCall, model_task_context, preview, shown

_SHOWN = shown("m")
_NOT_HIDDEN = (
    "(m.display_metadata IS NULL OR coalesce(json_extract(m.display_metadata, '$.hidden'), 0) = 0)"
)
_MESSAGE = "m.id, m.role, m.content, m.created_at, m.tool_calls, m.tool_name"

_COLUMNS = {"content": 1.0, "tool_name": 1.0, "tool_calls": 1.0, "title": 0.2}
_WEIGHTS = ", ".join(str(weight) for weight in _COLUMNS.values())
_MESSAGE_COLUMNS = "{" + " ".join(name for name in _COLUMNS if name != "title") + "}"


def _snippet_of(column: str | None) -> str:
    index = -1 if column is None else list(_COLUMNS).index(column)
    return f"snippet(messages_fts, {index}, '>>>', '<<<', '...', 40)"


# FTS5 tells which column matched best only through snippet(-1).
_SNIPPET = (
    f"CASE WHEN {_snippet_of(None)} = {_snippet_of('title')} THEN coalesce("
    f"nullif({_snippet_of('content')}, ''), nullif({_snippet_of('tool_calls')}, ''),"
    f" {_snippet_of('tool_name')}) ELSE {_snippet_of(None)} END"
)


@dataclass(frozen=True)
class PastMessage:
    """A stored message as the user saw it: what they wrote, never the copy sent to the model."""

    id: int
    role: Role
    content: str
    created_at: float
    tool_calls: Sequence[ToolCall] = ()
    tool_name: str | None = None


@dataclass(frozen=True)
class MessageMatch:
    message_id: int
    role: Role
    snippet: str
    session_id: str
    source: Source
    title: str | None
    started_at: float


@dataclass(frozen=True)
class MessageCandidate:
    """An eligible past-chat message considered for semantic retrieval."""

    message_id: int
    role: Role
    content: str
    session_id: str
    source: Source
    title: str | None
    started_at: float


@dataclass(frozen=True)
class Window:
    """Messages around an anchor, in order, the anchor included; empty when the anchor isn't
    one of the session's. Fewer `before` or `after` than the window means the session ends there."""

    messages: Sequence[PastMessage]
    before: int
    after: int


@dataclass(frozen=True)
class RecentSession:
    id: str
    source: Source
    title: str | None
    started_at: float
    last_activity_at: float
    message_count: int
    preview: str


def recent_sessions(
    connection: sqlite3.Connection,
    *,
    leave_out: str,
    limit: int,
    since: float | None = None,
    until: float | None = None,
    source: Source | None = None,
) -> list[RecentSession]:
    """Sessions of every source but `leave_out`, most recently active first."""
    clauses = ""
    params: list[object] = [leave_out]
    if source is not None:
        clauses += " AND s.source = ?"
        params.append(source)
    if since is not None:
        clauses += " AND s.last_activity_at >= ?"
        params.append(since)
    if until is not None:
        clauses += " AND s.started_at <= ?"
        params.append(until)
    params.append(limit)
    rows = _visible(
        connection,
        "SELECT s.id, s.source, s.title, s.started_at, s.last_activity_at, s.message_count,"
        " COALESCE((SELECT m.content FROM messages m WHERE m.session_id = s.id"
        f" AND m.role = 'user' AND {_SHOWN} ORDER BY m.id LIMIT 1), '')"
        f" FROM sessions s WHERE s.id != ?{clauses}"
        " ORDER BY s.last_activity_at DESC, s.rowid DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [
        RecentSession(session_id, src, title, started, last_active, count, preview(first))
        for session_id, src, title, started, last_active, count, first in rows
    ]


def matching_messages(
    connection: sqlite3.Connection,
    query: str,
    *,
    roles: Sequence[Role],
    leave_out: str,
    limit: int,
    since: float | None = None,
    until: float | None = None,
    source: Source | None = None,
) -> list[MessageMatch]:
    """Each session's best message of `roles` matching the model's search (`match_expression`),
    in every session but `leave_out`, of which only compacted messages count. A message holding
    every word comes before one found with its title's help; empty when the query has no words.

    CROSS JOIN keeps SQLite from running the whole match again for each chat's best message."""
    expression = match_expression(query, not_within=_MESSAGE_COLUMNS)
    if not expression:
        return []
    marks = ", ".join("?" for _ in roles)
    inner_filters = ""
    inner_params: list[object] = []
    if since is not None:
        inner_filters += " AND m.created_at >= ?"
        inner_params.append(since)
    if until is not None:
        inner_filters += " AND m.created_at <= ?"
        inner_params.append(until)
    if source is not None:
        inner_filters += (
            " AND EXISTS (SELECT 1 FROM sessions sf WHERE sf.id = m.session_id AND sf.source = ?)"
        )
        inner_params.append(source)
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
        f" AND (m.session_id != ? OR m.compacted = 1){inner_filters}"
        ") AS best ON best.id = messages_fts.rowid JOIN sessions s ON s.id = best.session_id"
        " WHERE messages_fts MATCH ? AND best.nth = 1"
        " ORDER BY best.title_only, best.score LIMIT ?",
        (
            f"{_MESSAGE_COLUMNS} : ({expression})",
            expression,
            *roles,
            leave_out,
            *inner_params,
            expression,
            limit,
        ),
    ).fetchall()
    return [MessageMatch(*row) for row in rows]


class _CandidateMessageOptions(TypedDict, total=False):
    roles: Required[Sequence[Role]]
    leave_out: Required[str]
    limit: int
    since: float | None
    until: float | None
    source: Source | None


def candidate_messages(
    connection: sqlite3.Connection,
    **options: Unpack[_CandidateMessageOptions],
) -> list[MessageCandidate]:
    """Most recent visible messages eligible for semantic search under the same filters as
    `matching_messages`, bounded to `limit` rows."""
    roles = options["roles"]
    leave_out = options["leave_out"]
    limit = options.get("limit", 500)
    since = options.get("since")
    until = options.get("until")
    source = options.get("source")
    if not roles or limit <= 0:
        return []
    marks = ", ".join("?" for _ in roles)
    filters = ""
    params: list[object] = [*roles, leave_out]
    if since is not None:
        filters += " AND m.created_at >= ?"
        params.append(since)
    if until is not None:
        filters += " AND m.created_at <= ?"
        params.append(until)
    if source is not None:
        filters += " AND s.source = ?"
        params.append(source)
    params.append(limit)
    # CROSS JOIN keeps SQLite walking `messages` in recency order and probing `sessions` by PK.
    rows = _visible(
        connection,
        "SELECT m.id, m.role, m.content, s.id, s.source, s.title, s.started_at"
        " FROM messages m CROSS JOIN sessions s ON s.id = m.session_id"
        f" WHERE {_SHOWN} AND {_NOT_HIDDEN} AND m.role IN ({marks})"
        " AND length(trim(m.content)) > 0"
        f" AND (m.session_id != ? OR m.compacted = 1){filters}"
        " ORDER BY m.created_at DESC, m.id DESC LIMIT ?",
        tuple(params),
    ).fetchall()
    return [MessageCandidate(*row) for row in rows]


def is_compacted(connection: sqlite3.Connection, session_id: str, message_id: int) -> bool:
    found = connection.execute(
        "SELECT 1 FROM messages WHERE id = ? AND session_id = ? AND compacted = 1",
        (message_id, session_id),
    ).fetchone()
    return found is not None


def session_messages(connection: sqlite3.Connection, session_id: str) -> list[PastMessage]:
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
