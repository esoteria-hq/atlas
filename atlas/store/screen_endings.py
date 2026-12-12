"""How each step Atlas asked the user for on the cloud computer ended (`done`, `skipped`,
`closed` or `expired`), by its ask, under the chat that shows its card."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

type Ending = Literal["done", "skipped", "closed", "expired"]


@dataclass(frozen=True)
class ScreenEnding:
    ask: str
    ending: Ending


def keep(
    database: sqlite3.Connection, session_id: str, ask: str, ending: Ending, *, now: float
) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO screen_endings(session_id,ask,ending,ended_at) VALUES(?,?,?,?) "
            "ON CONFLICT(session_id,ask) DO UPDATE SET ending=excluded.ending,"
            "ended_at=excluded.ended_at",
            (session_id, ask, ending, now),
        )


def of_session(database: sqlite3.Connection, session_id: str) -> list[ScreenEnding]:
    """The chat's endings, oldest first."""
    return [
        ScreenEnding(row[0], row[1])
        for row in database.execute(
            "SELECT ask,ending FROM screen_endings WHERE session_id=? ORDER BY ended_at,rowid",
            (session_id,),
        )
    ]
