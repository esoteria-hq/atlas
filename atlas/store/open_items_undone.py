"""The Open items an undone Rolodex ask added, closed with its undo."""

import sqlite3
from dataclasses import dataclass

from atlas.store import open_item_routines, open_items, tasks
from atlas.store.db import transaction

UNDONE = "Undone: the user undid the Rolodex change this came from."


@dataclass(frozen=True)
class Undone:
    """The items closed, and the work (`left`) and routines that stopped, for the caller to let
    go."""

    items: tuple[str, ...]
    left: tuple[str, ...]
    routines: tuple[open_item_routines.Stopped, ...]


def close_for(database: sqlite3.Connection, ask: str, *, closer: str, now: float) -> Undone:
    """Close as not needed every item still open that the work of the ask `ask` added; an item it
    only changed stays. `closer` is the task undoing it, or "" for the user's own Undo."""
    asked = tasks.find(database, ask)
    if asked is None:
        return Undone((), (), ())
    rows = database.execute(
        "SELECT id,origin_task_id FROM open_items WHERE status='open' AND origin_task_id IS NOT "
        "NULL ORDER BY created_at,id"
    ).fetchall()
    closed: list[str] = []
    left: list[str] = []
    routines: list[open_item_routines.Stopped] = []
    with transaction(database):
        for identifier, origin in rows:
            author = tasks.find(database, origin)
            item = open_items.get(database, identifier)
            if author is None or item is None or tasks.root(database, author).id != ask:
                continue
            item = open_items.change(
                database,
                identifier,
                item.revision,
                {},
                evidence=UNDONE,
                task_id=closer,
                now=now,
                resolution="not_applicable",
                stopped=left,
            )
            routines += open_item_routines.stop_for(database, item, asked, now)
            closed.append(identifier)
    return Undone(tuple(closed), tuple(left), tuple(routines))
