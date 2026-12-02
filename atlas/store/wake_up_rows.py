"""The Wake-up inbox's rows (`proactive_observations`) as the Cards log reads them: what started a
piece of Atlas's own work, its app (the row's source), the sender's address and the thread as the
change named them (both kept after the context thins at a day), whether the user wrote it, and the
Decision model's verdict (`ambient_decisions`)."""

import sqlite3
from dataclasses import dataclass
from typing import cast

from atlas.store.observations import THREAD


@dataclass(frozen=True)
class WakeUpRow:
    id: str
    source: str
    connection_id: str
    # What started the look: event, connection, check, round or tidy_up (`Observation.origin`).
    origin: str
    received_at: float
    task_id: str | None
    thread: str
    sender: str | None
    from_user: bool
    # The Decision model's verdict: whether it woke Atlas; None when it gave none.
    woke: bool | None


_SELECT = (
    "SELECT o.id,o.source,o.connection_id,o.origin_kind,o.received_at,o.task_id,"
    f"{THREAD},json_extract(o.context_json,'$.message.sender.address'),"
    "json_extract(o.context_json,'$.from_user'),d.woke FROM proactive_observations o "
    "LEFT JOIN ambient_decisions d ON d.observation_id=o.id"
)


def received(database: sqlite3.Connection, since: float, until: float) -> list[WakeUpRow]:
    """Every row received in [since, until), oldest first."""
    rows = database.execute(
        f"{_SELECT} WHERE o.received_at>=? AND o.received_at<? ORDER BY o.received_at,o.id",
        (since, until),
    ).fetchall()
    return [_row(row) for row in rows]


def find(database: sqlite3.Connection, row_id: str) -> WakeUpRow | None:
    row = database.execute(f"{_SELECT} WHERE o.id=?", (row_id,)).fetchone()
    return _row(row) if row else None


def first_of(database: sqlite3.Connection, task_id: str) -> WakeUpRow | None:
    """The first row admitted to the work `task_id`, the one that started it; None for work no
    row started."""
    row = database.execute(
        f"{_SELECT} WHERE o.task_id=? ORDER BY o.received_at,o.id LIMIT 1", (task_id,)
    ).fetchone()
    return _row(row) if row else None


def _row(row: tuple[object, ...]) -> WakeUpRow:
    identifier, source, connection, origin, at, task, thread, sender, mine, woke = row
    return WakeUpRow(
        id=str(identifier),
        source=str(source),
        connection_id=str(connection),
        origin=str(origin),
        received_at=cast(float, at),
        task_id=None if task is None else str(task),
        thread=str(thread),
        sender=None if sender is None else str(sender),
        from_user=mine == 1,
        woke=None if woke is None else woke == 1,
    )
