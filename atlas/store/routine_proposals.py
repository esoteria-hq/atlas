"""Routine proposals, retired: no code reads or writes the table, which still holds old
proposals' routine definitions until a migration drops it. Forget everything empties it."""

import sqlite3

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step


def forget_all(database: sqlite3.Connection) -> None:
    with transaction(database):
        database.execute("DELETE FROM routine_proposals")


FORGETTING = (
    Step(
        "routine proposals",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
