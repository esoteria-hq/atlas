"""The routines still without a description for the user, each to have one written once."""

import sqlite3

from atlas.store.db import transaction

MOST_TRIES = 3


def waiting(database: sqlite3.Connection) -> list[str]:
    """The ids of the routines the app shows that still have no description, oldest saved first:
    never a built-in brief, a deleted routine or an Open item's check."""
    return [
        row[0]
        for row in database.execute(
            "SELECT id FROM routines WHERE description IS NULL AND deleted=0 "
            "AND id NOT LIKE 'brief:%' AND description_tries<? "
            "AND id NOT IN (SELECT routine_id FROM open_item_checks) ORDER BY created_at,id",
            (MOST_TRIES,),
        )
    ]


def written(database: sqlite3.Connection, routine_id: str, revision: int, description: str) -> bool:
    """Keep `description`, written from the routine at `revision`; False when the routine was
    saved again meanwhile or has one already, which then stands."""
    with transaction(database):
        return bool(
            database.execute(
                "UPDATE routines SET description=? "
                "WHERE id=? AND revision=? AND description IS NULL",
                (description, routine_id, revision),
            ).rowcount
        )


def failed(database: sqlite3.Connection, routine_id: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE routines SET description_tries=description_tries+1 WHERE id=?", (routine_id,)
        )
