"""Long source data a task reads (a tool result, a long request, a Subagent's report) bounded for
the model: the whole of it is kept as a saved result in the task's session, which `Read`
and `SearchFiles` open. Retained sources from before saved results stay readable within
authenticated task visibility (`read`, `source_lines`)."""

import hashlib
import logging
import re
import sqlite3

from atlas.source_refs import (
    MAX_REFS,
    SourceRef,
    current_sources,
    inherit_sources,
    merged_sources,
    read_sources,
    sources_json,
)
from atlas.store import saved_results, tasks
from atlas.store.db import transaction
from atlas.text_security import redact

logger = logging.getLogger(__name__)

# Past this many UTF-8 bytes a source is saved and the model gets its start, end and where it is:
# Grok Bot's size for a connector result it writes to a file (sand-eval-runner.cjs:414909-414938).
# Live 2026-11-05..10, results up to the 80,000 before went whole and were resent every step.
SOURCE_BYTES = 40_000
# The start and end such a source is sent as, in UTF-8 bytes like the limit: a text of Japanese
# mail is three bytes a character.
_HEAD_BYTES, _TAIL_BYTES = 20_000, 4_000
READ_CHARS = 32_000
REPORT_CHARS = 12_000


def bounded(
    database: sqlite3.Connection, task: tasks.Task, label: str, text: str, *, now: float
) -> str:
    """Keep sources over SOURCE_BYTES durably; return a bounded head/tail reference copy."""
    if len(text.encode()) <= SOURCE_BYTES:
        return text
    text = redact(text)
    head, tail = _chars_within(text, _HEAD_BYTES), _chars_within(text[::-1], _TAIL_BYTES)
    return _reference(database, task, label, text, now=now, head=head, tail=tail)


def _chars_within(text: str, size: int) -> int:
    """How many of `text`'s first characters fit in `size` UTF-8 bytes."""
    return len(text.encode()[:size].decode(errors="ignore"))


def preview(
    database: sqlite3.Connection,
    task: tasks.Task,
    label: str,
    text: str,
    *,
    now: float,
    room: int,
) -> str:
    """A short start and end of `text` within `room` characters, the whole of it saved, whatever
    its size: for a result that would take one model response's results past their shared
    limit. With too little room for a start and end, only where it is saved."""
    head, tail = (4_000, 1_000) if room >= 6_000 else (0, 0)
    return _reference(database, task, label, redact(text), now=now, head=head, tail=tail)


def report(
    database: sqlite3.Connection, task: tasks.Task, label: str, text: str, *, now: float
) -> str:
    """A Subagent's report as its parent reads it: at most REPORT_CHARS characters, the full
    text kept durably for ReadRetainedSource when it is longer."""
    if len(text) <= REPORT_CHARS:
        return text
    return _reference(database, task, label, redact(text), now=now, head=9_000, tail=2_500)


def references(database: sqlite3.Connection, task: tasks.Task) -> tuple[SourceRef, ...]:
    """Possible sources for an already-authorized task report, bounded with explicit omissions."""
    rows = database.execute(
        "SELECT source_refs FROM messages WHERE task_id=? AND source_refs IS NOT NULL"
        " ORDER BY id DESC LIMIT ?",
        (task.id, MAX_REFS + 1),
    ).fetchall()
    groups = [read_sources(row[0]) for row in rows[:MAX_REFS]]
    if len(rows) > MAX_REFS:
        groups.insert(0, (SourceRef(kind="additional sources omitted"),))
    return merged_sources(groups)


def _reference(
    database: sqlite3.Connection,
    task: tasks.Task,
    label: str,
    text: str,
    *,
    now: float,
    head: int,
    tail: int,
) -> str:
    try:
        saved = saved_results.save(task.session_id, label, text, now=now)
    except OSError:
        logger.exception("couldn't save %s; retained in the database instead", label)
        return _retained(database, task, label, text, now=now, head=head, tail=tail)
    path = f"saved/{saved.name}.txt"
    size = f"{len(text):,} characters, {len(saved.lines):,} lines"
    header = f"[Saved result: {label}; {path}; {size}."
    if not head:
        reading = "Read reads any part and SearchFiles finds words in it.]"
        return f"{header} None of it is shown here; {reading}"
    # The start is whole saved lines, so the offset reads on from exactly where it stops.
    shown = lines_within(saved.lines, head)
    rest = "\n".join(saved.lines[shown:])
    if len(rest) <= tail:
        return f"{header}]\n" + "\n".join(saved.lines)
    reading = (
        f"Read with offset {shown + 1} reads on from where the start stops,"
        " and SearchFiles finds words in it.]"
    )
    return (
        f"{header} Only the start and the end are below; {reading}\n"
        + "\n".join(saved.lines[:shown])
        + f"\n[Middle left out; read it from {path}]\n"
        + (rest[-tail:] if tail else "")
    )


def lines_within(lines: tuple[str, ...], chars: int) -> int:
    """How many of `lines` from the first fit in `chars` characters, joined."""
    shown, used = 0, -1
    for line in lines:
        used += len(line) + 1
        if used > chars:
            break
        shown += 1
    return shown


def _retained(
    database: sqlite3.Connection,
    task: tasks.Task,
    label: str,
    text: str,
    *,
    now: float,
    head: int,
    tail: int,
) -> str:
    source_id = hashlib.sha256(
        (task.id + label + text + sources_json(current_sources())).encode()
    ).hexdigest()
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO task_sources (id,task_id,label,content,created_at,source_refs) "
            "VALUES (?,?,?,?,?,?)",
            (source_id, task.id, label, text, now, sources_json(current_sources())),
        )
    header = f"[Saved result: {label}; source_id={source_id}; {len(text)} characters."
    reading = f"Read with path saved/{source_id}.txt reads any part.]"
    if not head:
        return f"{header} None of it is shown here; {reading}"
    return (
        f"{header} Only the start and the end are below; {reading}\n"
        + text[:head]
        + f"\n[Middle left out; read it from saved/{source_id}.txt]\n"
        + (text[-tail:] if tail else "")
    )


def source_lines(
    database: sqlite3.Connection, task: tasks.Task, source_id: str
) -> tuple[str, ...] | None:
    """A retained source's whole text as saved-result lines, or None when there is none by that
    id or the task may not read it."""
    row = database.execute(
        "SELECT task_id,content,source_refs FROM task_sources WHERE id=?", (source_id,)
    ).fetchone()
    owner = tasks.find(database, row[0]) if row else None
    if owner is None or not _visible(database, task, owner):
        return None
    inherit_sources(read_sources(row[2]))
    return tuple(saved_results.wrapped(row[1]))


def read(
    database: sqlite3.Connection,
    task: tasks.Task,
    source_id: str,
    offset: int,
    limit: int,
    query: str | None = None,
) -> dict[str, object]:
    """Read character offsets within the same family or an earlier terminal task in this session.

    Return an error dictionary when inaccessible; cap each read at READ_CHARS characters.
    """
    row = database.execute(
        "SELECT task_id,label,content,source_refs FROM task_sources WHERE id=?", (source_id,)
    ).fetchone()
    owner = tasks.find(database, row[0]) if row else None
    if owner is None or not _visible(database, task, owner):
        return {"error": "This source is not available to the current task."}
    inherit_sources(read_sources(row[3]))
    text: str = row[2]
    if query:
        found = re.compile(re.escape(query), re.IGNORECASE).search(text, max(0, offset))
        if found is None:
            return {"source_id": source_id, "found": False, "total_chars": len(text)}
        offset = max(0, found.start() - 500)
    start = min(len(text), max(0, offset))
    end = min(len(text), start + max(1, min(limit, READ_CHARS)))
    return {
        "source_id": source_id,
        "label": row[1],
        "offset": start,
        "next_offset": end,
        "total_chars": len(text),
        "content": text[start:end],
        "complete": end >= len(text),
    }


def _visible(database: sqlite3.Connection, task: tasks.Task, owner: tasks.Task) -> bool:
    return tasks.root(database, task).id == tasks.root(database, owner).id or (
        task.session_id == owner.session_id
        and owner.message_id < task.message_id
        and tasks.terminal(owner)
    )
