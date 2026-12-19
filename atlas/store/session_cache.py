"""Bounded per-connection read cache for `sessions.active_history`, invalidated on any
same-connection or cross-connection commit via `db.change_stamp`."""

import sqlite3
import threading
import weakref
from collections import OrderedDict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from atlas.store.sessions import StoredMessage

type HistoryKey = tuple[str, str | None]
type HistoryEntry = tuple[tuple[int, int], tuple["StoredMessage", ...]]

_AT_MOST = 64
_lock = threading.Lock()
_cache: weakref.WeakKeyDictionary[sqlite3.Connection, OrderedDict[HistoryKey, HistoryEntry]] = (
    weakref.WeakKeyDictionary()
)


def get(
    connection: sqlite3.Connection, key: HistoryKey, stamp: tuple[int, int]
) -> tuple["StoredMessage", ...] | None:
    """Return cached active history when `connection`'s `stamp` matches, else None."""
    try:
        with _lock:
            per_conn = _cache.get(connection)
            if per_conn is None:
                return None
            entry = per_conn.get(key)
            if entry is None or entry[0] != stamp:
                return None
            per_conn.move_to_end(key)
            return entry[1]
    except TypeError:
        return None


def put(
    connection: sqlite3.Connection,
    key: HistoryKey,
    stamp: tuple[int, int],
    stored: tuple["StoredMessage", ...],
) -> None:
    """Cache `stored` at `stamp` unless `connection` has an open transaction."""
    if connection.in_transaction:
        return
    try:
        with _lock:
            per_conn = _cache.get(connection)
            if per_conn is None:
                per_conn = OrderedDict[HistoryKey, HistoryEntry]()
                _cache[connection] = per_conn
            per_conn[key] = (stamp, stored)
            per_conn.move_to_end(key)
            while len(per_conn) > _AT_MOST:
                per_conn.popitem(last=False)
    except TypeError:
        return
