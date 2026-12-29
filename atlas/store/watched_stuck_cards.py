"""The engine's own Stuck cards for what it watches itself, one open card for each thing by its
key."""

import sqlite3
from typing import Final

from atlas.store import execution_cards, notifications, stuck_cards, task_states, waits
from atlas.store.db import transaction

CONNECT: Final = waits.CONNECT
TRY_AGAIN: Final = waits.TRY_AGAIN


def stick(
    database: sqlite3.Connection,
    task_id: str,
    wait: waits.Wait,
    reason: str,
    now: float,
    *,
    fix: stuck_cards.Fix = "try_again",
    connector: str | None = None,
) -> None:
    """Leave the work waiting on the user and tell them once; work that completed or was stopped
    meanwhile stays as it is, with no stuck card."""
    with transaction(database):
        if task_states.wait_on_the_rep(database, task_id, wait, now=now, result=reason):
            stuck_cards.mark(database, task_id, reason, fix=fix, connector=connector, now=now)
            notifications.record(database, task_id, now)


def since(database: sqlite3.Connection, key: str, now: float) -> float:
    """When what `key` names first went wrong, counting from `now` when it is new."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO watched_stuck_cards(key,since) VALUES(?,?)", (key, now)
        )
        return float(
            database.execute(
                "SELECT since FROM watched_stuck_cards WHERE key=?", (key,)
            ).fetchone()[0]
        )


def count_again_from(database: sqlite3.Connection, prefix: str, now: float) -> None:
    """Count again from `now` for the keys starting `prefix` that have no card yet."""
    with transaction(database):
        database.execute(
            "UPDATE watched_stuck_cards SET since=? "
            "WHERE substr(key,1,length(?))=? AND task_id IS NULL",
            (now, prefix, prefix),
        )


def open_task(database: sqlite3.Connection, key: str) -> str | None:
    """The task of the open card for what `key` names; None before it has one."""
    row = database.execute("SELECT task_id FROM watched_stuck_cards WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def adopt_open(database: sqlite3.Connection, key: str, origin_id: str, now: float) -> str | None:
    """Re-link an open connection stuck card for `origin_id` to `key` if `watched_stuck_cards`
    lost track of it, so a second open card is never created alongside it."""
    row = database.execute(
        "SELECT c.task_id FROM execution_cards c "
        "JOIN stuck_cards s ON s.task_id=c.task_id "
        "JOIN tasks t ON t.id=c.task_id "
        "WHERE c.origin_kind='connection' AND c.origin_id=? AND c.visible=1 "
        "AND t.status NOT IN ('completed', 'failed', 'stopped') "
        "ORDER BY c.scheduled_at DESC, c.rowid DESC LIMIT 1",
        (origin_id,),
    ).fetchone()
    if row is None:
        return None
    task_id = str(row[0])
    with transaction(database):
        database.execute(
            "INSERT INTO watched_stuck_cards(key,since,task_id) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "task_id=COALESCE(watched_stuck_cards.task_id, excluded.task_id)",
            (key, now, task_id),
        )
    return open_task(database, key)


def last_settled_at(database: sqlite3.Connection, origin_id: str) -> float | None:
    """When the most recent hidden settled or stopped connection card for `origin_id` ended."""
    row = database.execute(
        "SELECT t.updated_at FROM execution_cards c "
        "JOIN tasks t ON t.id=c.task_id "
        "WHERE c.origin_kind='connection' AND c.origin_id=? AND c.visible=0 "
        "AND t.status IN ('completed', 'stopped') "
        "ORDER BY t.updated_at DESC, c.rowid DESC LIMIT 1",
        (origin_id,),
    ).fetchone()
    return float(row[0]) if row is not None and row[0] is not None else None


def holds(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the task is the engine's own Stuck card, which never runs a model."""
    return (
        database.execute("SELECT 1 FROM watched_stuck_cards WHERE task_id=?", (task_id,)).fetchone()
        is not None
    )


def stopped(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the user stopped the card: it stays off until what it is about is well again."""
    row = database.execute("SELECT status FROM tasks WHERE id=?", (task_id,)).fetchone()
    return bool(row and row[0] == "stopped")


def keys(database: sqlite3.Connection, prefix: str) -> list[str]:
    return [
        row[0]
        for row in database.execute(
            "SELECT key FROM watched_stuck_cards WHERE substr(key,1,length(?))=?", (prefix, prefix)
        )
    ]


def opened(
    database: sqlite3.Connection,
    key: str,
    task_id: str,
    *,
    title: str,
    text: str,
    origin_id: str,
    fix: stuck_cards.Fix,
    connector: str | None,
    now: float,
) -> None:
    """Make `task_id` the card for what `key` names; it tells the user once. Never overwrites an
    already-open card for `key`."""
    with transaction(database):
        existing = open_task(database, key)
        if existing is not None and existing != task_id:
            if not stopped(database, existing):
                reword(
                    database,
                    existing,
                    title=title,
                    text=text,
                    fix=fix,
                    connector=connector,
                    now=now,
                )
            return
        database.execute(
            "INSERT INTO execution_cards(task_id,routine_id,title,scheduled_at,origin_kind,"
            "origin_id) VALUES(?,NULL,?,?,'connection',?)",
            (task_id, title, now, origin_id),
        )
        database.execute(
            "INSERT INTO routine_progress(task_id,progress_json,quiet) VALUES(?,'{}',1)",
            (task_id,),
        )
        database.execute(
            "INSERT INTO watched_stuck_cards(key,since,task_id) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET "
            "task_id=COALESCE(watched_stuck_cards.task_id, excluded.task_id)",
            (key, now, task_id),
        )
        stick(database, task_id, CONNECT, text, now, fix=fix, connector=connector)


def reword(
    database: sqlite3.Connection,
    task_id: str,
    *,
    title: str,
    text: str,
    fix: stuck_cards.Fix,
    connector: str | None,
    now: float,
) -> None:
    """Reword the card as things stand now, without telling the user again. One that already says
    so is left alone: two loops reword it, and a write by either wakes the other."""
    with transaction(database):
        if database.execute(
            "SELECT 1 FROM execution_cards c JOIN stuck_cards s ON s.task_id=c.task_id "
            "JOIN tasks t ON t.id=c.task_id WHERE c.task_id=? AND c.title=? AND s.reason=? "
            "AND s.fix=? AND s.connector IS ? AND s.stuck_task_id=c.task_id AND s.said=0 "
            "AND (t.status!='waiting' OR t.result IS ?)",
            (task_id, title, text, fix, connector if fix == "connect" else None, text),
        ).fetchone():
            return
        database.execute("UPDATE execution_cards SET title=? WHERE task_id=?", (title, task_id))
        stuck_cards.mark(database, task_id, text, fix=fix, connector=connector, now=now)
        database.execute(
            "UPDATE tasks SET result=? WHERE id=? AND status='waiting'", (text, task_id)
        )


def wait_again(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """After the user's Try again while it is still wrong; True when the card was put back."""
    with transaction(database):
        return task_states.wait_on_the_rep(database, task_id, CONNECT, now=now, only_if_ready=True)


def settle(database: sqlite3.Connection, key: str, now: float) -> None:
    """What `key` names is well again: its card completes quietly, its notifications settled."""
    if (
        database.execute("SELECT 1 FROM watched_stuck_cards WHERE key=? LIMIT 1", (key,)).fetchone()
        is None
    ):
        return
    with transaction(database):
        task_id = open_task(database, key)
        if task_id:
            task_states.done(database, task_id, now=now)
            execution_cards.hide(database, task_id)
            stuck_cards.clear(database, [task_id])
        database.execute("DELETE FROM watched_stuck_cards WHERE key=?", (key,))
