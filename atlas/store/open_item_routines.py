"""The routines Atlas scheduled for an Open item, and stopping them when the item is resolved."""

import sqlite3
from dataclasses import dataclass

from atlas.store import open_items, routine_automation, tasks
from atlas.store.lifecycles import ROUTINE_AUTOMATION


@dataclass(frozen=True)
class Stopped:
    """A routine stopped with its item: its id and name, and the runs to interrupt."""

    routine_id: str
    name: str
    task_ids: list[str]


def tied_item(database: sqlite3.Connection, task: tasks.Task, named: str | None) -> str | None:
    """The Open item a routine Atlas schedules from `task` is for: the item `named`, else the
    item whose check this run is, else the one open item this run added or changed; None when
    there is none or several. ValueError when the named item isn't open."""
    if named is not None:
        item = open_items.get(database, named)
        if item is None or item.status != "open":
            raise ValueError(
                "That Open item isn't open; find the open item with UpdateOpenItems, or leave "
                "open_item_id out."
            )
        return item.id
    root = tasks.root(database, task)
    # A check's card names its item; a check routine's of the release before names it through
    # that routine.
    check = database.execute(
        "SELECT i.id FROM execution_cards c LEFT JOIN open_item_checks k "
        "ON k.routine_id=c.routine_id JOIN open_items i ON i.id=COALESCE(c.open_item_id,k.item_id) "
        "WHERE c.task_id=? AND c.origin_kind='check' AND i.status='open'",
        (root.id,),
    ).fetchone()
    if check:
        return check[0]
    changed = database.execute(
        "WITH RECURSIVE family(id) AS (SELECT ? UNION SELECT t.id FROM tasks t "
        "JOIN family f ON t.parent_id=f.id) "
        "SELECT DISTINCT h.item_id FROM open_item_history h JOIN open_items i ON i.id=h.item_id "
        "WHERE h.task_id IN (SELECT id FROM family) AND i.status='open' LIMIT 2",
        (root.id,),
    ).fetchall()
    return changed[0][0] if len(changed) == 1 else None


def tie(database: sqlite3.Connection, item_id: str, routine_id: str, now: float) -> None:
    """In the caller's save transaction: the routine serves this item."""
    database.execute(
        "INSERT OR IGNORE INTO open_item_routines(item_id,routine_id,created_at) VALUES(?,?,?)",
        (item_id, routine_id, now),
    )


def untie(database: sqlite3.Connection, routine_id: str) -> None:
    """The rep made the routine their own goal: no item's resolution stops it any more."""
    database.execute("DELETE FROM open_item_routines WHERE routine_id=?", (routine_id,))


def stop_for(
    database: sqlite3.Connection, item: open_items.Item, task: tasks.Task, now: float
) -> list[Stopped]:
    """In the resolving transaction: stop Atlas's live routines for the resolved `item`, each
    with its derived routines, recording the resolution on each tie. A routine the rep made, or
    one still serving another open item, keeps running. The routine whose run `task` belongs to
    stops without stopping that run and its Subagents, which are the ones resolving the item."""
    rows = database.execute(
        "SELECT l.routine_id,r.name FROM open_item_routines l JOIN routines r ON r.id=l.routine_id "
        "JOIN routine_automation a ON a.routine_id=r.id "
        "WHERE l.item_id=? AND l.stopped_at IS NULL AND r.origin!='routine' "
        f"AND a.state IN {ROUTINE_AUTOMATION.sql('live')} "
        "AND NOT EXISTS (SELECT 1 FROM open_item_routines o "
        "JOIN open_items i ON i.id=o.item_id WHERE o.routine_id=l.routine_id "
        "AND o.item_id!=l.item_id AND i.status='open') ORDER BY l.created_at,l.routine_id",
        (item.id,),
    ).fetchall()
    root = tasks.root(database, task)
    own = database.execute("SELECT routine_id FROM routine_runs WHERE task_id=?", (root.id,))
    running = {row[0] for row in own.fetchall()}
    resolving = [each.id for each in tasks.with_subagents(database, root.id)]
    why = f"Its Open item “{item.text}” was closed ({item.status.replace('_', ' ')})."
    stopped: list[Stopped] = []
    for routine_id, name in rows:
        keeping = resolving if routine_id in running else ()
        ids = routine_automation.stop_tree(database, routine_id, now, why=why, keeping=keeping)
        database.execute(
            "UPDATE open_item_routines SET stopped_with=?,stopped_revision=?,stopped_at=? "
            "WHERE item_id=? AND routine_id=?",
            (item.status, item.revision, now, item.id, routine_id),
        )
        stopped.append(Stopped(routine_id, name, ids))
    return stopped
