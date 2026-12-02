"""What an Open item's Next check runs with, kept on the item
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md): whose work it finishes (Atlas's own,
or a task the user asked for, with that request's words for when the task is gone), the limits
the work that wrote the item carried, and the end date of the goal it serves. The first work to
write the item says whose it is; later writers only add their limits and bring the end date
nearer, so a later look by Atlas never widens or narrows what the user asked for."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import execution_cards, round_started, tasks

type Whose = Literal["atlas_initiated", "task_continuation"]

# The most of the limits an item keeps, as a routine's scope was held to.
_MOST_LIMIT_CHARS = 24000


@dataclass(frozen=True)
class Kept:
    """An item's Next check's authority. `origin` None: no work has written the item since it
    began keeping one, so its check is Atlas's own."""

    origin: Whose | None
    continues_task_id: str | None
    request: str
    limits: list[str]
    ends_at: float | None


def of(database: sqlite3.Connection, item_id: str) -> Kept | None:
    """The authority the item keeps; None for no such item."""
    row = database.execute(
        "SELECT check_origin,check_continues_task_id,check_request,check_limits_json,"
        "check_ends_at FROM open_items WHERE id=?",
        (item_id,),
    ).fetchone()
    if row is None:
        return None
    origin, continues, request, limits, ends_at = row
    return Kept(origin, continues, request or "", json.loads(limits or "[]"), ends_at)


def keep(
    database: sqlite3.Connection,
    item_id: str,
    root: tasks.Task,
    *,
    limits: list[str],
    ends_at: float | None,
) -> None:
    """In the caller's transaction: the root task `root` wrote the item. The first writer says
    whose work its check finishes, as a routine Atlas schedules says it (`_whose`); every writer
    adds `limits` and may bring the end date nearer, never later. ValueError, changing nothing,
    when the limits grow past what an item keeps."""
    kept = of(database, item_id)
    if kept is None:
        return
    merged = list(dict.fromkeys([*kept.limits, *limits]))
    if len(json.dumps(merged)) > _MOST_LIMIT_CHARS:
        raise ValueError("This item has too much retained scope; simplify what it keeps.")
    nearest = min((at for at in (kept.ends_at, ends_at) if at is not None), default=None)
    database.execute(
        "UPDATE open_items SET check_limits_json=?,check_ends_at=? WHERE id=?",
        (json.dumps(merged) if merged else None, nearest, item_id),
    )
    if kept.origin is None:
        whose, continues = _whose(database, root.id)
        database.execute(
            "UPDATE open_items SET check_origin=?,check_continues_task_id=?,check_request=? "
            "WHERE id=? AND check_origin IS NULL",
            (whose, continues, root.instruction, item_id),
        )
        round_started.item_written(database, item_id, root)


def lift_end(database: sqlite3.Connection, item_id: str, now: float) -> None:
    """The user's Resume lifts an end date that has passed, else no check of the item runs
    again."""
    database.execute(
        "UPDATE open_items SET check_ends_at=NULL WHERE id=? AND check_ends_at<=?", (item_id, now)
    )


def _whose(database: sqlite3.Connection, root_id: str) -> tuple[Whose, str]:
    """Whose work a check of an item `root_id` wrote finishes, and the task it continues: Atlas's
    own work stays Atlas's own; a check that was itself a continuation continues the task that one
    does; anything else the user started (their chat, a routine's run) is the task continued."""
    started = execution_cards.origin(database, root_id)
    if started.origin == "atlas_initiated":
        return "atlas_initiated", root_id
    if started.origin == "task_continuation" and started.continues_task_id:
        return "task_continuation", started.continues_task_id
    return "task_continuation", root_id
