"""Long source data a task reads (a tool result, a long request, a Subagent's report) bounded for
the model: the whole of it is kept as a saved result in the task's session."""

import hashlib
import logging
import re
import sqlite3
from dataclasses import dataclass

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

SOURCE_BYTES = 40_000
_HEAD_BYTES, _TAIL_BYTES = 20_000, 4_000
TOOL_SOURCE_BYTES = 16_000
TOOL_HEAD_BYTES, TOOL_TAIL_BYTES = 6_000, 2_000
READ_CHARS = 32_000
REPORT_CHARS = 12_000


@dataclass(frozen=True)
class TaskSource:
    """Where a bounded or previewed source belongs and when it was saved."""

    database: sqlite3.Connection
    task: tasks.Task
    label: str
    now: float


@dataclass(frozen=True)
class SpillBudget:
    """Byte limits and saved-file reading capabilities for bounding one source."""

    max_bytes: int = SOURCE_BYTES
    head_bytes: int = _HEAD_BYTES
    tail_bytes: int = _TAIL_BYTES
    can_read: bool = True
    can_search: bool = True


DEFAULT_BUDGET = SpillBudget()


def bounded_with(source: TaskSource, text: str, *, budget: SpillBudget = DEFAULT_BUDGET) -> str:
    """Keep sources over `budget.max_bytes` durably; return a bounded head/tail reference copy."""
    if len(text.encode()) <= budget.max_bytes:
        return text
    text = redact(text)
    head = _chars_within(text, budget.head_bytes)
    tail = _chars_within(text[::-1], budget.tail_bytes)
    return _reference(source, text, head=head, tail=tail, budget=budget)


def bounded(
    database: sqlite3.Connection, task: tasks.Task, label: str, text: str, *, now: float
) -> str:
    """Keep sources over SOURCE_BYTES durably; return a bounded head/tail reference copy."""
    return bounded_with(TaskSource(database, task, label, now), text)


def _chars_within(text: str, size: int) -> int:
    return len(text.encode()[:size].decode(errors="ignore"))


def preview_with(
    source: TaskSource,
    text: str,
    *,
    room: int,
    budget: SpillBudget = DEFAULT_BUDGET,
) -> str:
    """A short start and end of `text` within `room` characters, the whole of it saved; with too
    little room for a start and end, only where it is saved."""
    head, tail = (4_000, 1_000) if room >= 6_000 else (0, 0)
    return _reference(source, redact(text), head=head, tail=tail, budget=budget)


def preview(
    database: sqlite3.Connection,
    task: tasks.Task,
    label: str,
    text: str,
    *,
    now: float,
    room: int,
) -> str:
    """A short start and end of `text` within `room` characters, the whole of it saved; with too
    little room for a start and end, only where it is saved."""
    return preview_with(TaskSource(database, task, label, now), text, room=room)


def report(
    database: sqlite3.Connection, task: tasks.Task, label: str, text: str, *, now: float
) -> str:
    """A Subagent's report as its parent reads it: at most REPORT_CHARS characters, the full
    text kept durably for ReadRetainedSource when it is longer."""
    if len(text) <= REPORT_CHARS:
        return text
    return _reference(
        TaskSource(database, task, label, now),
        redact(text),
        head=9_000,
        tail=2_500,
        budget=DEFAULT_BUDGET,
    )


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


def _reading_hint(offset: int | None, *, can_read: bool, can_search: bool) -> str:
    if not can_read:
        return "."
    if offset is None:
        search = " and SearchFiles finds words in it" if can_search else ""
        return f"; Read reads any part{search}."
    search = ", and SearchFiles finds words in it" if can_search else ""
    return f"; Read with offset {offset} reads on from where the start stops{search}."


def _reference(
    source: TaskSource,
    text: str,
    *,
    head: int,
    tail: int,
    budget: SpillBudget,
) -> str:
    try:
        saved = saved_results.save(source.task.session_id, source.label, text, now=source.now)
    except OSError:
        logger.exception("couldn't save %s; retained in the database instead", source.label)
        return _retained(source, text, head=head, tail=tail, can_read=budget.can_read)
    path = saved_results.saved_path(saved.name)
    size = f"{len(text):,} characters, {len(saved.lines):,} lines"
    header = f"[Saved result: {source.label}; {path}; {size}."
    if not head:
        reading = _reading_hint(None, can_read=budget.can_read, can_search=budget.can_search)
        return f"{header} None of it is shown here{reading}]"
    shown = lines_within(saved.lines, head)
    rest = "\n".join(saved.lines[shown:])
    if len(rest) <= tail:
        return f"{header}]\n" + "\n".join(saved.lines)
    reading = _reading_hint(shown + 1, can_read=budget.can_read, can_search=budget.can_search)
    middle = (
        f"\n[Middle left out; read it from {path}]\n"
        if budget.can_read
        else "\n[Middle left out]\n"
    )
    return (
        f"{header} Only the start and the end are below{reading}]\n"
        + "\n".join(saved.lines[:shown])
        + middle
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
    source: TaskSource,
    text: str,
    *,
    head: int,
    tail: int,
    can_read: bool = True,
) -> str:
    source_id = hashlib.sha256(
        (source.task.id + source.label + text + sources_json(current_sources())).encode()
    ).hexdigest()
    with transaction(source.database):
        source.database.execute(
            "INSERT OR IGNORE INTO task_sources (id,task_id,label,content,created_at,source_refs) "
            "VALUES (?,?,?,?,?,?)",
            (
                source_id,
                source.task.id,
                source.label,
                text,
                source.now,
                sources_json(current_sources()),
            ),
        )
    header = f"[Saved result: {source.label}; source_id={source_id}; {len(text)} characters."
    reading = (
        f"; Read with path {saved_results.saved_path(source_id)} reads any part.]"
        if can_read
        else ".]"
    )
    if not head:
        return f"{header} None of it is shown here{reading}"
    middle = (
        f"\n[Middle left out; read it from {saved_results.saved_path(source_id)}]\n"
        if can_read
        else "\n[Middle left out]\n"
    )
    return (
        f"{header} Only the start and the end are below{reading}\n"
        + text[:head]
        + middle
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
