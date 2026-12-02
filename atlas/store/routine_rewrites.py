"""The routines saved before the routine rework, each waiting to be rewritten once into the four
fields (`api.routine_rewrites`): listed by their migration, settled once rewritten or kept as they
were, and tried at most `MOST_TRIES` times."""

import sqlite3
from typing import Literal

from atlas.store.db import transaction

type Outcome = Literal["rewritten", "kept"]

# A routine whose rewrite failed this many times stays as it was.
MOST_TRIES = 3


def waiting(database: sqlite3.Connection) -> list[str]:
    """The ids of the routines still to rewrite, oldest saved first."""
    return [
        row[0]
        for row in database.execute(
            "SELECT w.routine_id FROM routine_rewrites w JOIN routines r ON r.id = w.routine_id"
            " WHERE w.finished_at IS NULL ORDER BY r.created_at, r.id"
        )
    ]


def settled(database: sqlite3.Connection, routine_id: str, outcome: Outcome, now: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE routine_rewrites SET finished_at = ?, outcome = ? WHERE routine_id = ?",
            (now, outcome, routine_id),
        )


def failed(database: sqlite3.Connection, routine_id: str, now: float) -> None:
    """One more failed try; the last one it may have keeps the routine as it was."""
    with transaction(database):
        database.execute(
            "UPDATE routine_rewrites SET tries = tries + 1 WHERE routine_id = ?", (routine_id,)
        )
        database.execute(
            "UPDATE routine_rewrites SET finished_at = ?, outcome = 'kept'"
            " WHERE routine_id = ? AND tries >= ?",
            (now, routine_id, MOST_TRIES),
        )
