"""One run per Open item at a time (docs/adr/2026-11-15-one-run-per-open-item.md): what a task of
Atlas's own work is on, and the work already at work on the same, which task pickup waits for."""

import json
import sqlite3
from collections.abc import Collection
from typing import Literal

from atlas.store import (
    comebacks,
    execution_cards,
    observations,
    one_card,
    open_items_file,
    task_progress,
    tasks,
    waits,
)
from atlas.store.db import transaction

# What each card origin's work holds (docs/adr/2026-11-15-one-run-per-open-item.md).
_HOLDS: dict[str, Literal["reaches", "acts"]] = {
    "event": "reaches",
    "connection": "reaches",
    "check": "reaches",
    "routine": "acts",
}


def keys(database: sqlite3.Connection, root_id: str) -> frozenset[str]:
    """What the root task `root_id` works on: its card's Open item, the thread of the change that
    started it, and every item and thread its work reached (`touch`); none for the user's own
    work."""
    card = _own_card(database, root_id) or _comeback(database, root_id)
    if card is None:
        return frozenset()
    card_id, item = card
    found = {f"item:{item}"} if item else set[str]()
    found |= {
        f"item:{touched}"
        for (touched,) in database.execute(
            "SELECT item_id FROM open_item_touches WHERE task_id=?", (root_id,)
        )
    }
    found |= {
        _thread(connection, thread)
        for connection, thread in database.execute(
            "SELECT connection_id,thread FROM thread_touches WHERE task_id=?", (root_id,)
        )
    }
    for (receipt,) in database.execute(
        "SELECT id FROM proactive_observations WHERE task_id=?", (card_id,)
    ).fetchall():
        change = observations.find(database, receipt)
        if change is not None:
            found.add(_thread(change.connection_id, observations.thread_of(change)))
    return frozenset(found)


def touch(
    database: sqlite3.Connection,
    task: tasks.Task,
    items: Collection[str],
    *,
    now: float,
    threads: Collection[tuple[str, str]] = (),
    reads: bool = False,
) -> str | None:
    """Adds `items` (`reads` when the call only read them) and `threads` to what `task`'s root
    works on. Returns the id of the root task at work on one of them that `task` waits for before
    it acts; None when it carries on."""
    root = tasks.root(database, task)
    holds = _holds(database, root.id)
    if holds is None:
        return None
    if holds == "acts" and reads:
        items = ()
    if not items and not threads:
        return None
    with transaction(database):
        database.executemany(
            "INSERT OR IGNORE INTO open_item_touches(task_id,item_id) "
            "SELECT ?,id FROM open_items WHERE id=?",
            [(root.id, item) for item in items],
        )
        database.executemany(
            "INSERT OR IGNORE INTO thread_touches(task_id,connection_id,thread) VALUES (?,?,?)",
            [(root.id, connection, thread) for connection, thread in threads],
        )
    if task.parent_id is not None:
        return None
    wanted = {f"item:{item}" for item in items} | {_thread(*each) for each in threads}
    return _at_work_on(database, frozenset(wanted), root.id, now, task.owner or "")


def _thread(connection_id: str, thread: str) -> str:
    return f"thread:{connection_id}:{thread}"


def held_by(
    database: sqlite3.Connection, task: tasks.Task, *, now: float, owner: str
) -> str | None:
    """The id of the root task at work on what `task` works on, which `task` waits for; None when
    it may start. Only a root task waits, and two tasks carrying on a busy model's retry never wait
    for each other."""
    if task.parent_id is not None:
        return None
    return _at_work_on(
        database,
        keys(database, task.id),
        task.id,
        now,
        owner,
        retries=not task_progress.retrying(database, task.id),
    )


def _at_work_on(
    database: sqlite3.Connection,
    wanted: frozenset[str],
    besides: str,
    now: float,
    owner: str,
    *,
    retries: bool = True,
) -> str | None:
    if not wanted:
        return None
    on_its_way = sorted(waits.ON_ITS_WAY | waits.RESUMING)
    marks = ",".join("?" * len(on_its_way))
    retrying = f"OR (status='ready' AND {task_progress.RETRYING}) " if retries else ""
    for (other,) in database.execute(
        "WITH RECURSIVE up(id,parent_id) AS (SELECT id,parent_id FROM tasks "
        "WHERE (status='running' AND (owner=? OR lease_until>?)) "
        f"OR (status='waiting' AND wait_reason IN ({marks})) {retrying}"
        "UNION SELECT t.id,t.parent_id FROM tasks t JOIN up ON t.id=up.parent_id) "
        "SELECT id FROM up WHERE parent_id IS NULL AND id<>? ORDER BY id",
        (owner, now, *on_its_way, besides),
    ).fetchall():
        if keys(database, str(other)) & wanted:
            return str(other)
    return None


def _own_card(database: sqlite3.Connection, root_id: str) -> tuple[str, str | None] | None:
    found = _held_card(database, root_id)
    return (found[0], found[1]) if found else None


def _holds(database: sqlite3.Connection, root_id: str) -> Literal["reaches", "acts"] | None:
    found = _held_card(database, root_id)
    if found is None:
        return _HOLDS["check"] if _comeback(database, root_id) else None
    return found[2]


def _comeback(database: sqlite3.Connection, root_id: str) -> tuple[str, str] | None:
    item = comebacks.item_of(database, root_id)
    return (root_id, item) if item else None


def _held_card(
    database: sqlite3.Connection, root_id: str
) -> tuple[str, str | None, Literal["reaches", "acts"]] | None:
    card = _card(database, root_id)
    if card is None:
        return None
    row = database.execute(
        "SELECT c.origin_kind,COALESCE(c.open_item_id,k.item_id) FROM execution_cards c "
        "LEFT JOIN open_item_checks k ON k.routine_id=c.routine_id WHERE c.task_id=?",
        (card,),
    ).fetchone()
    if row is None or row[0] not in _HOLDS:
        return None
    return card, row[1], _HOLDS[row[0]]


def _card(database: sqlite3.Connection, root_id: str) -> str | None:
    row = database.execute("SELECT 1 FROM execution_cards WHERE task_id=?", (root_id,)).fetchone()
    return root_id if row else execution_cards.carries_on_card(database, root_id)


def beside_a_waiting_card(
    database: sqlite3.Connection,
    task: tasks.Task,
    threads: Collection[tuple[str, str]],
    *,
    now: float,
) -> str | None:
    """Why `task`'s reply in one of `threads` doesn't go because other work's card there waits on
    the user's decision (docs/adr/2026-11-16-news-never-waits-behind-the-users-decision.md); None
    when it goes."""
    root = tasks.root(database, task)
    own = _own_card(database, root.id)
    if own is None or _holds(database, root.id) != "reaches":
        return None
    for connection, thread in threads:
        for card, item in _cards_in(database, connection, thread, besides=root.id):
            if card != own[0] and item and execution_cards.waits_on_rep(database, card):
                return one_card.refusal(one_card.where(database, own[0], item, now=now))
    return None


def changed_meanwhile(database: sqlite3.Connection, task: tasks.Task, *, now: float) -> list[str]:
    """What other work changed on what the root task `task` works on since the task began; empty
    for a helper, or when nothing changed."""
    own = _own_card(database, task.id) if task.parent_id is None else None
    if own is None:
        return []
    seen = task.created_at
    items: set[str] = set()
    cards: dict[str, str | None] = {}
    for key in keys(database, task.id):
        kind, _, rest = key.partition(":")
        if kind == "item":
            items.add(rest)
            cards |= dict.fromkeys(_cards_on(database, rest), rest)
        else:
            connection, _, thread = rest.partition(":")
            cards |= dict(_cards_in(database, connection, thread, besides=task.id))
    cards.pop(own[0], None)
    items |= {item for item in cards.values() if item}
    told = [
        f"Open item {item} changed; it reads now:\n{block}"
        for item in sorted(items)
        if _changed_by_others(database, item, task.id, since=seen)
        and (block := open_items_file.block_of(database, item, now=now, reader=task.id))
    ]
    for card, item in sorted(cards.items()):
        asks = _asked_since(database, card, seen)
        if asks:
            on = f" on Open item {item}" if item else ""
            told.append(f"Card {card} of other work{on} waits on the user's decision: {asks}")
    return told


def _cards_in(
    database: sqlite3.Connection, connection: str, thread: str, *, besides: str
) -> list[tuple[str, str | None]]:
    found = [
        _own_card(database, str(other))
        for (other,) in database.execute(
            "SELECT task_id FROM thread_touches WHERE connection_id=? AND thread=? AND task_id<>? "
            "ORDER BY task_id",
            (connection, thread, besides),
        ).fetchall()
    ]
    return [card for card in found if card is not None]


def _cards_on(database: sqlite3.Connection, item: str) -> list[str]:
    return [
        str(card)
        for (card,) in database.execute(
            "SELECT task_id FROM execution_cards WHERE open_item_id=?", (item,)
        )
    ]


def _changed_by_others(
    database: sqlite3.Connection, item: str, root_id: str, *, since: float
) -> bool:
    for (author,) in database.execute(
        "SELECT task_id FROM open_item_history WHERE item_id=? AND at>?", (item, since)
    ).fetchall():
        found = tasks.find(database, author) if author else None
        if found is None or tasks.root(database, found).id != root_id:
            return True
    return False


def _asked_since(database: sqlite3.Connection, card: str, since: float) -> str:
    return "; ".join(
        str(summary)
        for (summary,) in database.execute(
            "SELECT summary FROM approvals WHERE status='pending' AND created_at>? "
            "AND id IN (SELECT value FROM json_each(?)) ORDER BY created_at",
            (since, json.dumps(execution_cards.reviews(database, card))),
        )
    )
