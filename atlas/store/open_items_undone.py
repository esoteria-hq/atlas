"""The Open items an undone Rolodex ask added, closed with its undo: undoing a change the user
asked for puts back every page that ask wrote (`rolodex_history.undo`), and what its work set out to
track goes too, so Atlas never follows up on a fact the user took back (live 2026-11-07 an undone
"Priya moved to Globex" left "Priya left Acme" open, and Atlas asked where Priya is now)."""

import sqlite3
from dataclasses import dataclass

from atlas.store import open_item_routines, open_items, tasks
from atlas.store.db import transaction

# What each closed item's history says, and why it closed.
UNDONE = "Undone: the user undid the Rolodex change this came from."


@dataclass(frozen=True)
class Undone:
    """The items closed (`items`), the work their cards held that stopped (`left`) and Atlas's
    routines for them that stopped (`routines`), for the caller to let go."""

    items: tuple[str, ...]
    left: tuple[str, ...]
    routines: tuple[open_item_routines.Stopped, ...]


def close_for(database: sqlite3.Connection, ask: str, *, closer: str, now: float) -> Undone:
    """Close as not needed every item still open that the work of the ask `ask` (the root task of
    the user's chat or Compose run) added; an item it only changed stays, as later work may rest
    on it. `closer` is the task undoing it, or "" for the user's own Undo in History."""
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
