"""Which of Perplexity's monitors each web watch of a routine drives: one per routine and watch
(`watch`, the key `api.web_watch` makes of the watch's fields), so a changed watch is a new key
and gets a new monitor. A routine's Stop or Delete leaves its rows and its monitors paused, as both
can be undone (Switch on, Undo)."""

import sqlite3
from dataclasses import dataclass

from atlas.store.db import transaction


@dataclass(frozen=True)
class WebMonitor:
    routine_id: str
    watch: str
    monitor_id: str


def of_routine(database: sqlite3.Connection, routine_id: str) -> list[WebMonitor]:
    rows = database.execute(
        "SELECT routine_id,watch,monitor_id FROM web_monitors WHERE routine_id=? ORDER BY watch",
        (routine_id,),
    ).fetchall()
    return [WebMonitor(*row) for row in rows]


def keep(database: sqlite3.Connection, routine_id: str, watch: str, monitor_id: str) -> None:
    with transaction(database):
        database.execute(
            "INSERT OR REPLACE INTO web_monitors(routine_id,watch,monitor_id) VALUES(?,?,?)",
            (routine_id, watch, monitor_id),
        )


def forget(database: sqlite3.Connection, routine_id: str, watch: str) -> None:
    with transaction(database):
        database.execute(
            "DELETE FROM web_monitors WHERE routine_id=? AND watch=?", (routine_id, watch)
        )
