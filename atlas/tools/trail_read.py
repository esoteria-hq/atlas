"""ReadTrail: the chat reads What Atlas did (the Trail) for a period, so "what did you send this
month?" is answered from Atlas's own records, not from what the chat remembers."""

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta, tzinfo
from typing import Any

from atlas.config import rep_timezone
from atlas.store import trail_kept
from atlas.store.search import match_expression
from atlas.store.trail import ByKind, Entry
from atlas.text_security import redact
from atlas.tools.registry import JsonObject, ToolContext, register, tool_error

DAYS = 30
MOST = 200
_BODY_CHARS = 600

_SAY_SO: dict[ByKind, str] = {
    "yes": "the user's yes on its card",
    "spoken": "the user's spoken yes",
    "typed": "the user typing to send it",
    "asked": "the user asked for it",
    "routine": "a routine",
    "own": "Atlas's own work",
    "round": "Atlas's hourly round",
    "tidy_up": "Atlas's hourly tidy-up",
    "rule": "the user's rule",
    "always_allow": "Always allow",
    "auto_review": "Auto Review let it go",
    "allowed_once": "Allow once",
}

SCHEMA: JsonObject = {
    "description": (
        "Read What Atlas did, Atlas's own record of everything it sent, did and made for the "
        "user: emails, Slack messages, texts and invites that went out, changes it made, "
        "documents and briefs, routine runs, Rolodex readings. Returns them newest first, each "
        "saying when, what, to whom, on whose say-so (the user's yes on a card, a rule, Auto "
        "Review, a routine, the user asking) and whether it went with no card. Use it before "
        "saying what "
        "Atlas sent or did over any period ('what went out without asking me this month?'), and "
        "answer from these records, never from the chat. Read-only. Not for what Atlas learned "
        "(RecallMemory) or for the words of an earlier chat (SearchPastChats)."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "since": {
                "type": "string",
                "description": (
                    f"The first day to read, YYYY-MM-DD in the user's time. Default {DAYS} days "
                    "ago."
                ),
            },
            "until": {
                "type": "string",
                "description": "The last day to read, YYYY-MM-DD in the user's time; default today",
            },
            "went_out": {
                "type": "boolean",
                "description": "Only what left under the user's name: sends, posts, invites.",
            },
            "query": {
                "type": "string",
                "description": (
                    "Optional keyword or FTS5 search over what Atlas did: matches action text, "
                    "recipients, subjects, message bodies, details, and say-so."
                ),
            },
            "limit": {
                "type": "integer",
                "minimum": 1,
                "maximum": MOST,
                "description": f"Most records to return, newest first (default 50, max {MOST}).",
            },
        },
    },
}


def read_trail(args: JsonObject, context: ToolContext) -> str:
    zone = rep_timezone() or UTC
    today = context.clock().astimezone(zone).date()
    since = _day(args.get("since"), today - timedelta(days=DAYS))
    until = _day(args.get("until"), today)
    if since is None or until is None:
        return tool_error("since and until are days written YYYY-MM-DD.")
    if since > until:
        return tool_error("since comes after until.")
    limit = args.get("limit", 50)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= MOST:
        return tool_error(f"limit is a whole number from 1 to {MOST}.")
    went_out = args.get("went_out") is True
    query_raw = args.get("query")
    if query_raw is not None and not isinstance(query_raw, str):
        return tool_error("query must be a string.")
    query = query_raw.strip() if isinstance(query_raw, str) else ""
    records = [
        entry
        for entry in trail_kept.kept(context.database, zone)
        if entry.live is None
        and since <= _local(entry.at, zone).date() <= until
        and (entry.out or not went_out)
    ]
    records.sort(key=lambda entry: (entry.at, entry.id), reverse=True)
    if query:
        records = _filter_by_query(records, query)
    result = {
        "from": since.isoformat(),
        "to": until.isoformat(),
        "timezone": str(zone),
        "count": len(records),
        "records": [_record(entry, zone) for entry in records[:limit]],
    }
    return redact(json.dumps(result, ensure_ascii=False))


def _searchable_text(entry: Entry) -> str:
    parts = [entry.text, entry.detail or "", entry.origin or ""]
    if entry.by is not None:
        parts.append(_SAY_SO[entry.by.kind])
        if entry.by.name:
            parts.append(entry.by.name)
    if entry.sent is not None:
        parts.extend(entry.sent.to)
        if entry.sent.subject:
            parts.append(entry.sent.subject)
        if entry.sent.body:
            parts.append(entry.sent.body)
    if entry.changed:
        parts.extend(entry.changed)
    return "\n".join(part for part in parts if part)


def _filter_by_query(records: list[Entry], query: str) -> list[Entry]:
    if not records:
        return []
    blobs = [_searchable_text(entry) for entry in records]
    expr = match_expression(query)
    if expr:
        conn = sqlite3.connect(":memory:")
        try:
            conn.execute(
                "CREATE VIRTUAL TABLE trail_fts USING fts5("
                "text, tokenize='porter unicode61 remove_diacritics 2')"
            )
            conn.executemany(
                "INSERT INTO trail_fts(rowid, text) VALUES (?, ?)",
                list(enumerate(blobs)),
            )
            rows = conn.execute(
                "SELECT rowid FROM trail_fts WHERE trail_fts MATCH ? "
                "ORDER BY bm25(trail_fts), rowid",
                (expr,),
            ).fetchall()
            if rows:
                return [records[int(rowid)] for (rowid,) in rows]
        except sqlite3.OperationalError:
            pass
        finally:
            conn.close()
    needle = query.casefold()
    return [entry for entry, blob in zip(records, blobs, strict=True) if needle in blob.casefold()]


def _record(entry: Entry, zone: tzinfo) -> dict[str, Any]:
    record: dict[str, Any] = {
        "at": _local(entry.at, zone).isoformat(timespec="minutes"),
        "what": entry.text,
        "went_out": entry.out,
        "went_with_no_card": entry.went_without_card,
    }
    if entry.detail:
        record["detail"] = entry.detail
    if entry.by is not None:
        say_so = _SAY_SO[entry.by.kind]
        record["say_so"] = f"{say_so}: {entry.by.name}" if entry.by.name else say_so
    if entry.sent is not None:
        record["to"] = list(entry.sent.to)
        if entry.sent.subject:
            record["subject"] = entry.sent.subject
        record["body"] = entry.sent.body[:_BODY_CHARS]
    if entry.run is not None:
        record["run"] = {"status": entry.run.status, "count": entry.run.count}
    return record


def _day(value: object, default: date) -> date | None:
    if value is None or value == "":
        return default
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value.strip())
    except ValueError:
        return None


def _local(at: float, zone: tzinfo) -> datetime:
    return datetime.fromtimestamp(at, zone)


register(
    "ReadTrail",
    SCHEMA,
    read_trail,
    namespace="atlas",
    step=("read", "what Atlas did"),
    status="remembering",
)
