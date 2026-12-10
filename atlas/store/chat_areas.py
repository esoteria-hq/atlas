"""A chat's work area (`sessions.area`), who chose it (`sessions.area_from`) and its starter:
written once when the chat is started from an area page or Atlas places it, and read for whatever
the chat holds, a Subagent's work as its chat's."""

import sqlite3
from collections.abc import Iterable
from typing import Literal, cast

from atlas.store.chat_lifecycles import WORK_AREAS
from atlas.store.db import transaction
from atlas.work_areas import WorkArea


def started_from(
    connection: sqlite3.Connection,
    session_id: str,
    *,
    area: WorkArea | None,
    starter: str | None,
) -> None:
    """The chat was started from `area`'s page, with `starter`: each is kept the first time it is
    given and never changed after."""
    with transaction(connection):
        if area is not None:
            WORK_AREAS.move(
                connection, session_id, area, sources=("unset",), sets={"area_from": "user"}
            )
        if starter is not None:
            connection.execute(
                "UPDATE sessions SET starter = ? WHERE id = ? AND starter IS NULL",
                (starter, session_id),
            )


# The chat a session's work is for: the session of the root task up its Subagents' chain.
_CHAT_OF = (
    "WITH RECURSIVE up(session_id, parent_id) AS ("
    " SELECT session_id, parent_id FROM tasks WHERE session_id = ?"
    " UNION SELECT t.session_id, t.parent_id FROM up JOIN tasks t ON t.id = up.parent_id)"
    " SELECT session_id FROM up WHERE parent_id IS NULL LIMIT 1"
)


def place(connection: sqlite3.Connection, session_id: str, area: WorkArea | None) -> None:
    """`area` is the work of `session_id`'s chat (`work_area_rules`), unless that chat has one
    already: a Subagent's work places the chat it works for."""
    if area is None:
        return
    with transaction(connection):
        WORK_AREAS.move(
            connection,
            _chat_of(connection, session_id),
            area,
            sources=("unset",),
            sets={"area_from": "atlas"},
        )


def choose(
    connection: sqlite3.Connection, session_id: str, area: WorkArea | None
) -> WorkArea | None:
    """Move `session_id`'s root chat to the user's chosen `area` (or clear it when None)."""
    target = area if area is not None else "unset"
    chosen_from = "user" if area is not None else None
    with transaction(connection):
        WORK_AREAS.move(
            connection,
            _chat_of(connection, session_id),
            target,
            sets={"area_from": chosen_from},
        )
    return area


def chosen_area(connection: sqlite3.Connection, session_id: str) -> WorkArea | None:
    """The area the user chose for the chat `session_id`'s work is for, by starting it from an
    area page; None when Atlas placed it, it has none, or it was placed before who chose was
    kept."""
    row = connection.execute(
        "SELECT area FROM sessions WHERE id = ? AND area_from = 'user'",
        (_chat_of(connection, session_id),),
    ).fetchone()
    return cast(WorkArea, row[0]) if row else None


def _chat_of(connection: sqlite3.Connection, session_id: str) -> str:
    row = connection.execute(_CHAT_OF, (session_id,)).fetchone()
    return str(row[0]) if row else session_id


# Each session asked about, with the session of every task up its Subagents' chain: a Subagent's
# work has the area of the chat it works for.
_UP_TO_THE_CHAT = (
    "WITH RECURSIVE up(asked, task_id, parent_id, session_id) AS ("
    " SELECT t.session_id, t.id, t.parent_id, t.session_id FROM tasks t"
    " WHERE t.session_id IN ({marks})"
    " UNION SELECT up.asked, p.id, p.parent_id, p.session_id FROM up"
    " JOIN tasks p ON p.id = up.parent_id)"
    " SELECT up.asked, s.area FROM up JOIN sessions s ON s.id = up.session_id"
    " WHERE s.area IS NOT NULL"
    " UNION SELECT id, area FROM sessions WHERE id IN ({marks}) AND area IS NOT NULL"
)


def areas(connection: sqlite3.Connection, session_ids: Iterable[str]) -> dict[str, WorkArea]:
    """The work area of each of `session_ids` that has one: its own, or the chat's whose
    Subagent's it is."""
    asked = sorted(set(session_ids))
    if not asked:
        return {}
    marks = ",".join("?" * len(asked))
    rows = connection.execute(_UP_TO_THE_CHAT.format(marks=marks), (*asked, *asked))
    return {str(session_id): cast(WorkArea, area) for session_id, area in rows}


def starters_last_used(connection: sqlite3.Connection) -> dict[str, float]:
    """When the newest chat started with each starter began, by the starter's id."""
    rows = connection.execute(
        "SELECT starter, MAX(started_at) FROM sessions WHERE starter IS NOT NULL GROUP BY starter"
    )
    return {str(starter): float(at) for starter, at in rows}


def area_of(connection: sqlite3.Connection, session_id: str | None) -> WorkArea | None:
    """`session_id`'s work area (`areas`), None for none."""
    return areas(connection, [session_id]).get(session_id) if session_id else None


def placement(
    connection: sqlite3.Connection, session_id: str | None
) -> tuple[WorkArea, Literal["user", "atlas"] | None] | None:
    """The work area and who chose it for `session_id`'s root chat; None when untagged."""
    if not session_id:
        return None
    row = connection.execute(
        "SELECT area, area_from FROM sessions WHERE id = ? AND area IS NOT NULL",
        (_chat_of(connection, session_id),),
    ).fetchone()
    if row is None:
        return None
    chosen = cast(Literal["user", "atlas"] | None, row[1])
    return cast(WorkArea, row[0]), chosen
