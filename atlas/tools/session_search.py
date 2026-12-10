"""SearchPastChats and ReadTranscript.

Ports Hermes's `tools/session_search_tool.py` (commit 517b5e1); see THIRD_PARTY_NOTICES.md."""

import json
from collections.abc import Sequence
from datetime import UTC, date, datetime, time, tzinfo
from typing import Any, cast

from atlas.config import rep_timezone
from atlas.store.session_search import (
    MessageMatch,
    PastMessage,
    bookends,
    is_compacted,
    messages_around,
    recent_sessions,
    session_messages,
)
from atlas.store.sessions import Role, Session, Source, find_session
from atlas.text_security import redact
from atlas.tools.hybrid_search import hybrid_search_past_chats
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

_DEFAULT_LIMIT, _MAX_LIMIT = 3, 10
_DEFAULT_WINDOW, _MAX_WINDOW = 5, 20
_SCAN_LIMIT = 300
_SEARCHED_ROLES: tuple[Role, ...] = ("user", "assistant")
_VALID_SOURCES: frozenset[str] = frozenset({"chat", "compose", "job", "event", "round"})
_HIT_WINDOW, _BOOKEND = 5, 3
_WINDOW_CHARS, _BOOKEND_CHARS, _READ_CHARS = 4000, 1200, 2000
_READ_HEAD, _READ_TAIL = 20, 10

_NO_MATCH = (
    "No matching sessions found. FTS5 ANDs all terms by default — broaden with OR "
    "(`alpha OR beta`), exact-match with quoted phrases, exclude with NOT, or prefix-match with "
    "`deploy*`."
)
_COMPACT_HINT = (
    "To read more around a compact result, scroll: "
    "ReadTranscript(session_id=..., around_message_id=match_message_id)."
)
_SCROLL_HINT = (
    "Scroll forward: re-call with around_message_id = the LAST message's id; backward: the "
    "FIRST message's id (the boundary message repeats as an orientation marker). "
    "messages_before/messages_after < window means you've hit that end of the session."
)

_NOT_HISTORY = (
    " Searches conversation history ONLY: when the user gave a direct source (an email, a CRM"
    " record, a live system), inspect that first; never conclude 'not found' from history alone."
)
SEARCH: JsonObject = {
    "description": (
        "Recall past conversations: search your earlier sessions (chats with the user, Compose"
        " drafts, jobs and events) by words, or browse the recent ones with no query. Returns"
        " the top-N matching sessions, the top one with the messages around its match and its"
        " first and last words, the rest with their matching message; each names its session_id"
        " and match_message_id for ReadTranscript. Results are actual stored messages, no LLM."
        + _NOT_HISTORY
        + " Use for questions about past conversations: 'what did we decide about Acme's"
        " pricing', 'what did you draft for Priya', 'where did we leave the Globex renewal'."
        " Not for facts kept in memory (RecallMemory)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": (
                    "Keywords, phrases, or boolean expressions to find in past sessions. Omit"
                    " to browse recent sessions."
                ),
            },
            "since": {
                "type": "string",
                "description": (
                    "Optional start date or timestamp (YYYY-MM-DD or ISO datetime in the user's "
                    "timezone) to narrow matches or browse results."
                ),
            },
            "until": {
                "type": "string",
                "description": (
                    "Optional end date or timestamp (YYYY-MM-DD, inclusive of the whole day, or "
                    "ISO datetime in the user's timezone)."
                ),
            },
            "source": {
                "type": "string",
                "enum": ["chat", "compose", "job", "event", "round"],
                "description": (
                    "Optional session kind filter: 'chat' (user chats), 'compose' (drafts), "
                    "'job' (routines), 'event' (wake-ups), or 'round'."
                ),
            },
            "limit": {
                "type": "integer",
                "description": (
                    "Max sessions to return (default 3, max 10). Bump to 5–10 when the topic"
                    " likely spans several sessions and you want to pick the right one to read."
                ),
                "default": _DEFAULT_LIMIT,
            },
        },
        "required": [],
    },
}
READ: JsonObject = {
    "description": (
        "Read one of your earlier sessions in full (a chat with the user, a Compose draft, a job"
        " or an event). Returns its messages, or its first and last when it is long; with"
        " around_message_id, the window of messages either side of one message, whole, to scroll"
        " through it. Not for finding the session: SearchPastChats does that first. Results are"
        " actual stored messages, no LLM." + _NOT_HISTORY
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "session_id": {
                "type": "string",
                "description": "Required. The session to read: a session_id from SearchPastChats.",
            },
            "around_message_id": {
                "type": "integer",
                "description": (
                    "Message id to center a window on: match_message_id from SearchPastChats,"
                    " or any id from a prior window. Leave out to read the session."
                ),
            },
            "window": {
                "type": "integer",
                "description": (
                    "With around_message_id: messages to return on each side of it (it is always"
                    " included). Clamped to [1, 20]. Default 5."
                ),
                "default": _DEFAULT_WINDOW,
            },
        },
        "required": ["session_id"],
    },
}


def read_transcript(args: JsonObject, context: ToolContext) -> str:
    """ReadTranscript: one session read whole, or scrolled around one of its messages."""
    session_id = args.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        return tool_error("Give the session_id of the session to read, from SearchPastChats.")
    zone = rep_timezone() or UTC
    around = args.get("around_message_id")
    if around is not None:
        return _scroll(context, zone, session_id.strip(), around, args.get("window"))
    return _read(context, zone, session_id.strip())


async def session_search(args: JsonObject, context: ToolContext) -> str:
    """One recall, its shape picked by the arguments: scroll wins when an anchor is set, and a
    session_id reads (a SearchPastChats call in the old SearchPastChats shape reads as
    ReadTranscript does). Times are given in the user's timezone (UTC while it is unknown)."""
    zone = rep_timezone() or UTC
    session_id = args.get("session_id")
    if isinstance(session_id, str) and session_id.strip():
        around = args.get("around_message_id")
        if around is not None:
            return _scroll(context, zone, session_id.strip(), around, args.get("window"))
        return _read(context, zone, session_id.strip())
    limit = _clamp(args.get("limit"), _DEFAULT_LIMIT, 1, _MAX_LIMIT)
    since_ts, since_err = _bound(args.get("since"), zone, end_of_day=False, name="since")
    if since_err:
        return tool_error(since_err, success=False)
    until_ts, until_err = _bound(args.get("until"), zone, end_of_day=True, name="until")
    if until_err:
        return tool_error(until_err, success=False)
    if since_ts is not None and until_ts is not None and since_ts > until_ts:
        return tool_error("'since' comes after 'until'.", success=False)
    source_raw = args.get("source")
    source: Source | None = None
    if source_raw is not None and source_raw != "":
        if not isinstance(source_raw, str) or source_raw not in _VALID_SOURCES:
            return tool_error(
                "'source' must be one of: chat, compose, job, event, round.", success=False
            )
        source = cast(Source, source_raw)
    query = args.get("query")
    if not isinstance(query, str) or not query.strip():
        return _browse(context, zone, limit, since=since_ts, until=until_ts, source=source)
    return await _discover(
        context, zone, query.strip(), limit, since=since_ts, until=until_ts, source=source
    )


def _bound(
    raw: object, zone: tzinfo, *, end_of_day: bool, name: str
) -> tuple[float | None, str | None]:
    if raw is None or raw == "":
        return None, None
    if not isinstance(raw, str):
        return None, f"'{name}' must be YYYY-MM-DD or an ISO datetime."
    text = raw.strip()
    if len(text) == 10:
        try:
            day = date.fromisoformat(text)
        except ValueError:
            return None, f"'{name}' must be YYYY-MM-DD or an ISO datetime."
        moment = time(23, 59, 59, 999999) if end_of_day else time(0, 0, 0)
        return datetime.combine(day, moment, tzinfo=zone).timestamp(), None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None, f"'{name}' must be YYYY-MM-DD or an ISO datetime."
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=zone)
    return parsed.timestamp(), None


async def _discover(
    context: ToolContext,
    zone: tzinfo,
    query: str,
    limit: int,
    *,
    since: float | None = None,
    until: float | None = None,
    source: Source | None = None,
) -> str:
    matches = await hybrid_search_past_chats(
        context.database,
        query,
        roles=_SEARCHED_ROLES,
        leave_out=context.session_id,
        limit=_SCAN_LIMIT,
        since=since,
        until=until,
        source=source,
    )
    if not matches:
        return _ok(mode="discover", query=query, results=[], count=0, message=_NO_MATCH)
    best: dict[str, MessageMatch] = {}
    for match in sorted(matches, key=lambda match: match.source == "job"):
        if len(best) == limit:
            break
        best.setdefault(match.session_id, match)
    results = [
        _hit(context, zone, match, full=rank == 0) for rank, match in enumerate(best.values())
    ]
    return _ok(
        mode="discover", query=query, results=results, count=len(results), hint=_COMPACT_HINT
    )


def _hit(context: ToolContext, zone: tzinfo, match: MessageMatch, *, full: bool) -> JsonObject:
    database, anchor = context.database, match.message_id
    view = messages_around(database, match.session_id, anchor, window=_HIT_WINDOW)
    start: Sequence[PastMessage] = ()
    end: Sequence[PastMessage] = ()
    if full:
        window = [m for m in view.messages if m.id == anchor or m.role in _SEARCHED_ROLES]
        start, end = bookends(
            database,
            match.session_id,
            first_id=view.messages[0].id,
            last_id=view.messages[-1].id,
            roles=_SEARCHED_ROLES,
            count=_BOOKEND,
        )
    else:
        window = [m for m in view.messages if m.id == anchor]
    return {
        "session_id": match.session_id,
        "when": _time(match.started_at, zone),
        "source": match.source,
        "title": match.title,
        "matched_role": match.role,
        "match_message_id": anchor,
        "snippet": match.snippet,
        "bookend_start": [_shape(m, zone, cap=_BOOKEND_CHARS) for m in start],
        "messages": [_shape(m, zone, anchor=anchor, cap=_WINDOW_CHARS) for m in window],
        "bookend_end": [_shape(m, zone, cap=_BOOKEND_CHARS) for m in end],
        "messages_before": view.before,
        "messages_after": view.after,
        "detail": "full" if full else "compact",
    }


def _browse(
    context: ToolContext,
    zone: tzinfo,
    limit: int,
    *,
    since: float | None = None,
    until: float | None = None,
    source: Source | None = None,
) -> str:
    sessions = recent_sessions(
        context.database,
        leave_out=context.session_id,
        limit=limit,
        since=since,
        until=until,
        source=source,
    )
    results = [
        {
            "session_id": session.id,
            "title": session.title,
            "source": session.source,
            "started_at": _time(session.started_at, zone),
            "last_active": _time(session.last_activity_at, zone),
            "message_count": session.message_count,
            "preview": session.preview,
        }
        for session in sessions
    ]
    return _ok(
        mode="browse",
        results=results,
        count=len(results),
        message=(
            f"Showing {len(results)} most recent sessions. Pass a query= to search, or "
            "session_id+around_message_id to scroll."
        ),
    )


def _read(context: ToolContext, zone: tzinfo, session_id: str) -> str:
    session = find_session(context.database, session_id)
    if session is None:
        return tool_error(f"session_id not found: {session_id}", success=False)
    stored = session_messages(context.database, session_id)
    messages = [_shape(m, zone, cap=_READ_CHARS) for m in stored]
    total = len(messages)
    shown: JsonObject = {"truncated": False, "messages": messages}
    if total > _READ_HEAD + _READ_TAIL:
        shown = {
            "truncated": True,
            "messages": messages[:_READ_HEAD] + messages[-_READ_TAIL:],
            "message": (
                f"Session has {total} messages; showing first {_READ_HEAD} + last {_READ_TAIL}. "
                "Pass around_message_id (any id above) to scroll the middle."
            ),
        }
    return _ok(
        mode="read",
        session_id=session_id,
        session_meta=_meta(session, zone),
        message_count=total,
        **shown,
    )


def _scroll(context: ToolContext, zone: tzinfo, session_id: str, around: Any, window: Any) -> str:
    try:
        anchor = int(around)
    except (TypeError, ValueError):
        return tool_error("scroll requires integer around_message_id", success=False)
    window = _clamp(window, _DEFAULT_WINDOW, 1, _MAX_WINDOW)
    in_context = not is_compacted(context.database, session_id, anchor)
    if session_id == context.session_id and in_context:
        return tool_error(
            "scroll rejected: anchor lives in the current session (already in your active context)",
            success=False,
        )
    session = find_session(context.database, session_id)
    if session is None:
        return tool_error(f"session_id not found: {session_id}", success=False)
    view = messages_around(context.database, session_id, anchor, window=window)
    if not view.messages:
        return tool_error(
            f"around_message_id {anchor} not in session_id {session_id}", success=False
        )
    return _ok(
        mode="scroll",
        session_id=session_id,
        around_message_id=anchor,
        session_meta=_meta(session, zone),
        window=window,
        messages=[_shape(m, zone, anchor=anchor) for m in view.messages],
        messages_before=view.before,
        messages_after=view.after,
        hint=_SCROLL_HINT,
    )


def _meta(session: Session, zone: tzinfo) -> JsonObject:
    return {
        "when": _time(session.started_at, zone),
        "source": session.source,
        "title": session.title,
    }


def _shape(
    message: PastMessage, zone: tzinfo, *, anchor: int | None = None, cap: int | None = None
) -> JsonObject:
    shaped: JsonObject = {
        "id": message.id,
        "role": message.role,
        "content": message.content,
        "timestamp": _time(message.created_at, zone),
    }
    if message.tool_name:
        shaped["tool_name"] = message.tool_name
    if message.tool_calls:
        shaped["tool_calls"] = [
            {"name": call.name, "arguments": call.arguments} for call in message.tool_calls
        ]
    if message.id == anchor:
        shaped["anchor"] = True
    if cap is not None and len(message.content) > cap:
        shaped["content"] = message.content[:cap] + "…"
        shaped["content_truncated"] = True
        shaped["original_content_chars"] = len(message.content)
    return shaped


def _time(timestamp: float, zone: tzinfo) -> str:
    return datetime.fromtimestamp(timestamp, zone).strftime("%Y-%m-%d %H:%M %Z")


def _clamp(value: Any, default: int, low: int, high: int) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = default
    return max(low, min(number, high))


def _ok(**payload: Any) -> str:
    return redact(json.dumps({"success": True, **payload}, ensure_ascii=False))


register(
    "SearchPastChats",
    SEARCH,
    session_search,
    namespace="atlas",
    step=("search", "past conversations"),
    status="remembering",
    from_others=True,
)
register(
    "ReadTranscript",
    READ,
    read_transcript,
    namespace="atlas",
    step=("read", "a past conversation"),
    status="reading",
    from_others=True,
)
