"""What an Open item's Next check runs with, kept on the item
(docs/adr/2026-11-15-a-due-next-check-starts-a-wake-up.md)."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store import execution_cards, round_started, tasks

type Whose = Literal["atlas_initiated", "task_continuation"]

_MOST_LIMIT_CHARS = 24000


@dataclass(frozen=True)
class Kept:
    """`origin` None: no work has written the item since it began keeping one, so its check is
    Atlas's own."""

    origin: Whose | None
    continues_task_id: str | None
    request: str
    limits: list[str]
    ends_at: float | None


def of(database: sqlite3.Connection, item_id: str) -> Kept | None:
    """None for no such item."""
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
    """In the caller's transaction. The first writer says whose work its check finishes; every
    writer adds `limits` and may bring the end date nearer, never later. ValueError, changing
    nothing, when the limits grow past what an item keeps."""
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
    database.execute(
        "UPDATE open_items SET check_ends_at=NULL WHERE id=? AND check_ends_at<=?", (item_id, now)
    )


def _whose(database: sqlite3.Connection, root_id: str) -> tuple[Whose, str]:
    started = execution_cards.origin(database, root_id)
    if started.origin == "atlas_initiated":
        return "atlas_initiated", root_id
    if started.origin == "task_continuation" and started.continues_task_id:
        return "task_continuation", started.continues_task_id
    return "task_continuation", root_id
