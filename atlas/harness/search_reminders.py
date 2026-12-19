"""Engine-owned search widening reminders delivered via `atlas_news` outside untrusted tool
payloads when a filtered email, Slack, or connected-file search returns zero matches."""

import json
import sqlite3
from collections.abc import Sequence
from typing import Any, cast

from atlas.store.sessions import Message, active_messages
from atlas.tools.registry import concrete_call, parse_arguments

_EMAIL_FILTERS = frozenset(
    {"from", "to", "subject", "words", "after", "before", "unread", "has_attachment", "query"}
)
_FILE_FILTERS = frozenset({"words", "name", "type"})

EMAIL_WIDEN_REMINDER = (
    "Empty email search: one narrow query returning 0 threads does not mean the email is missing. "
    "Before concluding it is absent, broaden filters or call SearchEmailThreads with no filters "
    "(max_results=25) to list the newest threads."
)
SLACK_WIDEN_REMINDER = (
    "Empty Slack search: try fewer or simpler words, or call FindSlackPeopleAndChannels and "
    "ReadSlackConversation to inspect relevant channels before concluding Slack has no context."
)
FILES_WIDEN_REMINDER = (
    "Empty file search: try a shorter single keyword, call SearchConnectedFiles with no filters "
    "to list recent files, or open a known file ID or link directly with ReadConnectedFile."
)


def after_step(connection: sqlite3.Connection, session_id: str) -> list[str]:
    """Engine-owned widening reminders for empty filtered searches in the session's newest step."""
    return reminders_for_step(active_messages(connection, session_id))


def reminders_for_step(history: Sequence[Message]) -> list[str]:
    """Pure widening reminder check over `history`'s newest assistant step and its tool outputs."""
    step = next((m for m in reversed(history) if m.role == "assistant"), None)
    if step is None or not step.tool_calls:
        return []
    outputs = {
        message.tool_call_id: _parsed(message.content)
        for message in history
        if message.role == "tool" and message.display_metadata.ok is True
    }
    reminders: list[str] = []
    for call in step.tool_calls:
        body = outputs.get(call.call_id)
        if body is None:
            continue
        name, raw_args = concrete_call(call.name, call.arguments)
        args = parse_arguments(raw_args) or {}
        if (note := _note_for(name, args, body)) and note not in reminders:
            reminders.append(note)
    return reminders


def _parsed(content: str) -> dict[str, Any] | None:
    try:
        loaded: object = json.loads(content)
    except ValueError:
        return None
    return cast(dict[str, Any], loaded) if isinstance(loaded, dict) else None


def _note_for(name: str, args: dict[str, Any], body: dict[str, Any]) -> str | None:
    if (
        name == "SearchEmailThreads"
        and body.get("threads") == []
        and any(args.get(key) for key in _EMAIL_FILTERS)
    ):
        return EMAIL_WIDEN_REMINDER
    if name == "SearchSlack" and body.get("messages") == []:
        return SLACK_WIDEN_REMINDER
    if (
        name == "SearchConnectedFiles"
        and body.get("files") == []
        and any(args.get(key) for key in _FILE_FILTERS)
    ):
        return FILES_WIDEN_REMINDER
    return None
