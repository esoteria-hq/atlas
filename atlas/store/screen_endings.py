"""How each step Atlas asked the user for on the cloud computer ended, by its ask (a chat's
`browser_ask_user` call id, a helper job's task id, or a website card the user chose to send
themselves) under the chat that shows its card: `done`, `skipped` or `closed`, Grok Bot's three
endings. A later hand back of the same ask replaces it. Whether a hand back wakes Atlas is the
chat's hand-over's to say, not these (`api.screen_control.hand_back`)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction

type Ending = Literal["done", "skipped", "closed"]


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
