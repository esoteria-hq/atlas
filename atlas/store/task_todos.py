"""Task-owned checklist snapshots with bounded paging and atomic execution/revision fences."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Literal

from atlas.store import checkpoints, tasks
from atlas.store.db import transaction
from atlas.text_security import redact

type TodoStatus = Literal["pending", "in_progress", "blocked", "completed", "cancelled"]
STATUSES: tuple[TodoStatus, ...] = ("pending", "in_progress", "blocked", "completed", "cancelled")


@dataclass(frozen=True)
class TodoItem:
    id: str
    text: str
    status: TodoStatus
    note: str = ""


@dataclass(frozen=True)
class TodoPage:
    revision: int
    total: int
    counts: dict[str, int]
    items: list[TodoItem]
    offset: int
    next_offset: int | None


def open_items(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the task's to-do list still has items pending or in progress."""
    counts = page(database, task_id, limit=1).counts
    return counts["pending"] + counts["in_progress"] > 0


def page(
    database: sqlite3.Connection, task_id: str, *, offset: int = 0, limit: int = 50
) -> TodoPage:
    """Read one ordered page; counts describe the entire current list, including cancelled items."""
    if offset < 0 or not 1 <= limit <= 50:
        raise ValueError("Use a nonnegative offset and a page size from 1 to 50.")
    revision, items = _snapshot(database, task_id)
    return TodoPage(
        revision,
        len(items),
        {status: sum(item.status == status for item in items) for status in STATUSES},
        items[offset : offset + limit],
        offset,
        offset + limit if len(items) > offset + limit else None,
    )


def preview(database: sqlite3.Connection, task_id: str) -> dict[str, object] | None:
    """Project eight active items; completed history remains readable through paging."""
    revision, items = _snapshot(database, task_id)
    if not items:
        return None
    active = [item for item in items if item.status not in {"completed", "cancelled"}]
    active.sort(key=lambda item: {"in_progress": 0, "blocked": 1, "pending": 2}[item.status])
    return {
        "revision": revision,
        "total": len(items),
        "counts": {status: sum(item.status == status for item in items) for status in STATUSES},
        "items": [asdict(item) for item in active[:8]],
        "read_hint": (
            "Up to 8 active items show here. TodoWrite with merge true changes items by id;"
            " with merge false it replaces the whole list. Older snapshots are historical."
        ),
    }


def update(
    database: sqlite3.Connection,
    task: tasks.Task,
    records: Sequence[dict[str, object]],
    expected_revision: int,
    instruction_revision: str | None,
    *,
    now: float,
    replace: bool = False,
) -> TodoPage:
    """Upsert all records or none; omission preserves history unless `replace`, which keeps only
    the records given; no-op writes preserve revision."""
    if isinstance(expected_revision, bool) or expected_revision < 0:
        raise ValueError("Use a nonnegative expected_revision.")
    if not 1 <= len(records) <= 50:
        raise ValueError("Update between 1 and 50 items at once.")
    incoming = [_item(record) for record in records]
    if len({item.id for item in incoming}) != len(incoming):
        raise ValueError("Item IDs must be unique within an update.")
    with transaction(database):
        current = tasks.find(database, task.id)
        if (
            not tasks.owned(database, task, now=now)
            or current is None
            or current.superseded
            or current.wait_reason is not None
            or instruction_revision is None
            or checkpoints.revision(database, task) != instruction_revision
            # The executing checklist tool owns a started step; only uncertain effects block it.
            or database.execute(
                "SELECT 1 FROM task_steps WHERE task_id=? AND status='uncertain'",
                (task.id,),
            ).fetchone()
            is not None
        ):
            raise ValueError("This Task changed, stopped or is waiting; checklist update rejected.")
        revision, existing = _snapshot(database, task.id)
        if revision != expected_revision:
            raise ValueError(f"Checklist revision changed to {revision}; read it and retry.")
        combined = {item.id: item for item in existing}
        for item in incoming:
            previous = combined.get(item.id)
            if (
                previous is not None
                and previous.status in {"completed", "cancelled"}
                and (previous.status != item.status or previous.text != item.text)
                and not item.note.strip()
            ):
                raise ValueError(
                    "Explain why completed or cancelled work is being changed in its note."
                )
            combined[item.id] = item
        if replace:
            combined = {item.id: combined[item.id] for item in incoming}
        if len(combined) > 200:
            raise ValueError("A checklist holds at most 200 items; track larger work in batches.")
        merged = list(combined.values())
        if merged != existing:
            _store(database, task.id, revision + 1, merged, now)
    return page(database, task.id)


# A step held up on the user, once their answer is in: Atlas carries it on at once, so neither the
# list nor the model's Task note keeps saying it waits on them.
ANSWERED_NOTE = "The user answered; carrying on."


def carry_on_answered(database: sqlite3.Connection, task_id: str, *, now: float) -> None:
    """Mark the task's blocked items in progress, noted `ANSWERED_NOTE` and what held each up,
    as the user's answer resumes it; the model re-blocks any still held up by something else.
    Nothing when none is blocked."""
    revision, items = _snapshot(database, task_id)
    if not any(item.status == "blocked" for item in items):
        return
    carried = [_answered(item) if item.status == "blocked" else item for item in items]
    _store(database, task_id, revision + 1, carried, now)


def _answered(item: TodoItem) -> TodoItem:
    held = f" It was held up on: {item.note}" if item.note else ""
    return TodoItem(item.id, item.text, "in_progress", (ANSWERED_NOTE + held)[:1000])


def _store(
    database: sqlite3.Connection, task_id: str, revision: int, items: list[TodoItem], now: float
) -> None:
    database.execute(
        "INSERT INTO task_todos (task_id,revision,items_json,updated_at) VALUES (?,?,?,?) "
        "ON CONFLICT(task_id) DO UPDATE SET revision=excluded.revision,"
        "items_json=excluded.items_json,updated_at=excluded.updated_at",
        (task_id, revision, json.dumps([asdict(item) for item in items], ensure_ascii=False), now),
    )


def continue_list(database: sqlite3.Connection, task: tasks.Task, *, now: float) -> None:
    """Start a new root Task from its session's newest list (Hermes's `_hydrate_todo_store`): every
    item, status and note of the most recently updated list among the session's earlier root
    Tasks, under a revision of its own. Nothing when there is none."""
    database.execute(
        "INSERT INTO task_todos (task_id,revision,items_json,updated_at) "
        "SELECT ?,1,todos.items_json,? FROM task_todos todos JOIN tasks earlier "
        "ON earlier.id=todos.task_id WHERE earlier.session_id=? AND earlier.parent_id IS NULL "
        "AND earlier.id<>? ORDER BY todos.updated_at DESC,earlier.rowid DESC LIMIT 1",
        (task.id, now, task.session_id, task.id),
    )


def _snapshot(database: sqlite3.Connection, task_id: str) -> tuple[int, list[TodoItem]]:
    row = database.execute(
        "SELECT revision,items_json FROM task_todos WHERE task_id=?", (task_id,)
    ).fetchone()
    if row is None:
        return 0, []
    return row[0], [TodoItem(**record) for record in json.loads(row[1])]


def _item(record: dict[str, object]) -> TodoItem:
    if set(record) - {"id", "text", "status", "note"}:
        raise ValueError("Use only id, text, status and note on checklist items.")
    item_id = _text(record.get("id"), 64, "id")
    text = _text(record.get("text"), 300, "text")
    note = _text(record.get("note", ""), 1000, "note", empty=True)
    status = record.get("status")
    if status not in STATUSES:
        raise ValueError("Choose pending, in_progress, blocked, completed or cancelled.")
    return TodoItem(
        item_id,
        _text(redact(text), 300, "text"),
        STATUSES[STATUSES.index(status)],
        _text(redact(note), 1000, "note", empty=True),
    )


def _text(value: object, limit: int, name: str, *, empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > limit or (not empty and not value.strip()):
        raise ValueError(
            f"Item {name} must be text up to {limit} characters"
            + ("." if empty else " and nonempty.")
        )
    return value.strip()
