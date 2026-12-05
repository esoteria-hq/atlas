"""A chat's work area (`sessions.area`) and starter: written once when the chat is started from an
area page, and read for whatever the chat holds, a Subagent's work as its chat's."""

import sqlite3
from collections.abc import Iterable
from typing import cast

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
            WORK_AREAS.move(connection, session_id, area, sources=("unset",))
        if starter is not None:
            connection.execute(
                "UPDATE sessions SET starter = ? WHERE id = ? AND starter IS NULL",
                (starter, session_id),
            )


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


def area_of(connection: sqlite3.Connection, session_id: str | None) -> WorkArea | None:
    """`session_id`'s work area (`areas`), None for none."""
    return areas(connection, [session_id]).get(session_id) if session_id else None
