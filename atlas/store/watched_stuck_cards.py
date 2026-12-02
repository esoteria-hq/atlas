"""The engine's own Stuck cards for what it watches itself (a connection Atlas lost access to or
stopped observing, the calendar meeting briefs need), one open card for each thing by its key, kept
from when the thing first went wrong and settled out of sight once it is well again; and work left
waiting on the rep with its reason, its fix and one notice (`stick`). The reason and fix are kept
as every stuck card's are (`stuck_cards`), so all of them read one way."""

import sqlite3
from typing import Final

from atlas.store import execution_cards, notifications, stuck_cards, task_states, waits
from atlas.store.db import transaction

# The waits a Stuck card leaves for the rep: connect an app again, or try the work again (its
# Continue runs the same work once more).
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
    """Leave the work waiting on the user for `wait` with `reason` as the words its card reads and
    `fix` its fix, and tell the user once that its card is stuck (`notifications`). Work that
    completed or was stopped meanwhile stays as it is, with no stuck card."""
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
    """What the keys starting `prefix` name went wrong and has no card yet: it went wrong `now`,
    for a watcher whose grace is the quiet retries that run only while the engine does."""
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


def holds(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the task is the engine's own Stuck card, which never runs a model: Try again puts
    it back to its watcher's own pass, which settles it or leaves it waiting."""
    return (
        database.execute("SELECT 1 FROM watched_stuck_cards WHERE task_id=?", (task_id,)).fetchone()
        is not None
    )


def stopped(database: sqlite3.Connection, task_id: str) -> bool:
    """Whether the rep stopped the card: it stays off until what it is about is well again."""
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
    """Make `task_id` the card for what `key` names: it needs the rep's `fix` and tells them
    once; settling it later completes it quietly."""
    with transaction(database):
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
            "ON CONFLICT(key) DO UPDATE SET task_id=excluded.task_id",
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
    """The card says what is wrong as it stands now, with its fix, without telling the rep again."""
    with transaction(database):
        database.execute("UPDATE execution_cards SET title=? WHERE task_id=?", (title, task_id))
        stuck_cards.mark(database, task_id, text, fix=fix, connector=connector, now=now)
        database.execute(
            "UPDATE tasks SET result=? WHERE id=? AND status='waiting'", (text, task_id)
        )


def wait_again(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """After the rep's Try again while it is still wrong, the card waits for them again, already
    told; True when it was put back."""
    with transaction(database):
        return task_states.wait_on_the_rep(database, task_id, CONNECT, now=now, only_if_ready=True)


def settle(database: sqlite3.Connection, key: str, now: float) -> None:
    """What `key` names is well again: its card's work is done quietly and the card leaves the
    rep's view, its notifications settled."""
    with transaction(database):
        task_id = open_task(database, key)
        if task_id:
            task_states.done(database, task_id, now=now)
            execution_cards.hide(database, task_id)
            stuck_cards.clear(database, [task_id])
        database.execute("DELETE FROM watched_stuck_cards WHERE key=?", (key,))
