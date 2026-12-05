"""What a Comeback's turn is told, for the model alone
(docs/adr/2026-11-16-a-due-check-on-a-chats-item-comes-back-in-that-chat.md): its hidden wake
names the Open item of this chat that came due, and that nobody wrote; the Task note its run
writes first carries, once, what it knows as it starts (the item as a check's Wake-up reads it,
then what the item is, how long ago the user last wrote, how often Atlas wrote there on its own
since, what it last said and when it last came back, the chat's other open items) and the
request (`WOKEN`) that makes it news, not a click: it owes no reply
(`undelivered_reply.for_news`)."""

import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from atlas.harness.rep_time import on_rep_clock
from atlas.store import comebacks, next_checks, open_items, tasks
from atlas.store.sessions import active_messages
from atlas.tools.registry import concrete_call, parse_arguments

WOKEN = (
    "[Atlas note, not from the user] This turn owes no reply. Before you decide, re-read each "
    "source the item and this note name (reads only, nothing sent); then send one only when "
    'Proactivity\'s "When you come back to a quiet chat" calls for it.'
)
UNSOURCED = (
    "none recorded; re-read what this chat used (the pages, files or threads in its earlier turns)."
)
READ_HERE = "none recorded; re-read each thing this chat read:"
_READS_NAMED = 6
_SAID_CHARS = 300


def wake(item_id: str) -> str:
    """The hidden wake of a Comeback for the Open item `item_id`."""
    return (
        f"[Atlas note, not from the user] Nobody wrote. Open item {item_id} from this chat has "
        'come due, so this is a turn of your own here (Proactivity, "When you come back to a quiet '
        'chat"). What came due and what you know of this chat since is in the Task note.'
    )


def take(
    connection: sqlite3.Connection, task_id: str, *, now: float, zone: ZoneInfo | None
) -> list[str]:
    """The lines a Comeback's first Task note carries, written after its hidden wake; none once a
    note follows that wake, and none for any other task."""
    task = tasks.find(connection, task_id)
    item_id = comebacks.untold(connection, task_id)
    if task is None or item_id is None:
        return []
    told = [
        next_checks.context(connection, item_id, now=now, unsourced=_unsourced(connection, task)),
        _item(connection, item_id),
        _deadline(connection, task, item_id, now, zone),
        _since(connection, task, now, zone),
        _others(connection, task.session_id, item_id, zone),
    ]
    return [line for line in told if line]


def _unsourced(connection: sqlite3.Connection, task: tasks.Task) -> str:
    read = _reads(connection, task.session_id)
    return f"{READ_HERE} {'; '.join(read)}." if read else UNSOURCED


def _reads(connection: sqlite3.Connection, session_id: str) -> list[str]:
    history = active_messages(connection, session_id)
    failed = {
        message.tool_call_id
        for message in history
        if message.role == "tool" and "error" in (parse_arguments(message.content) or {})
    }
    read: dict[str, None] = {}
    for message in history:
        for call in message.tool_calls:
            name, raw = concrete_call(call.name, call.arguments)
            if call.call_id in failed or not (name.startswith("Read") or name == "WebFetch"):
                continue
            arguments = parse_arguments(raw) or {}
            named = next((value for value in arguments.values() if isinstance(value, str)), "")
            if named.strip():
                said = f"{name} {named.strip()}"
                read.pop(said, None)
                read[said] = None
    return list(read)[-_READS_NAMED:]


def _item(connection: sqlite3.Connection, item_id: str) -> str:
    item = open_items.get(connection, item_id)
    if item is None:
        return ""
    parts = [
        f"{label}: {next_checks.sentence(words)}"
        for label, words in (
            ("Next", item.next),
            ("Waiting on", "" if item.waiting_on == "none" else item.waiting_on),
            ("Done when", item.done_when),
        )
        if words.strip()
    ]
    if item.text.strip():
        parts.insert(0, f"The item: “{item.text.strip()}”.")
    return " ".join(parts)


_LAST_HOUR = 3600


def _deadline(
    connection: sqlite3.Connection,
    task: tasks.Task,
    item_id: str,
    now: float,
    zone: ZoneInfo | None,
) -> str:
    item = open_items.get(connection, item_id)
    if item is None or item.deadline is None or not now < item.deadline <= now + _LAST_HOUR:
        return ""
    came = comebacks.earlier(
        connection, task.session_id, since=item.deadline - _LAST_HOUR, besides=task.id
    )
    if any(comebacks.said(connection, each) for each in came):
        return ""
    return (
        f"Its deadline is {_clock(item.deadline, zone)}, {_ago(item.deadline - now)} from now: "
        "tell them once now."
    )


def _since(
    connection: sqlite3.Connection, task: tasks.Task, now: float, zone: ZoneInfo | None
) -> str:
    wrote = comebacks.last_wrote(connection, task.session_id)
    if wrote is None:
        return "The user hasn't written here."
    came = comebacks.earlier(connection, task.session_id, since=wrote, besides=task.id)
    said = [words for each in came if (words := comebacks.said(connection, each))]
    times = "1 time" if len(said) == 1 else f"{len(said)} times"
    last = f'; the last time you said: "{said[-1][:_SAID_CHARS]}"' if said else ""
    looked = tasks.find(connection, came[-1]) if came else None
    when = f" You last came back here {_ago(now - looked.created_at)} ago." if looked else ""
    return (
        f"The user last wrote here {_ago(now - wrote)} ago ({_clock(wrote, zone)}). "
        f"You have written here on your own {times} since then{last}.{when}"
    )


def _others(
    connection: sqlite3.Connection, session_id: str, item_id: str, zone: ZoneInfo | None
) -> str:
    listed = [
        f"{item.id} (“{item.text}”, Next check "
        f"{_clock(item.check_at, zone) if item.check_at is not None else 'none'})"
        for item in comebacks.others(connection, session_id, besides=item_id)
    ]
    return f"Other open items this chat opened: {'; '.join(listed) or 'none'}."


def _ago(seconds: float) -> str:
    minutes = max(0, int(seconds // 60))
    if minutes < 60:
        return "1 minute" if minutes == 1 else f"{minutes} minutes"
    if minutes < 48 * 60:
        hours = minutes // 60
        return "1 hour" if hours == 1 else f"{hours} hours"
    return f"{minutes // (24 * 60)} days"


def _clock(at: float, zone: ZoneInfo | None) -> str:
    return on_rep_clock(datetime.fromtimestamp(at, UTC), zone)
