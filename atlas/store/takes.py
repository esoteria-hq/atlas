"""Dictate takes: what was said, the front app, where the text went, how long it took; all of
it gone on Forget everything."""

import sqlite3
from dataclasses import dataclass
from datetime import datetime

from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step


@dataclass(frozen=True)
class Take:
    id: str
    started_at: datetime
    app: str | None
    text: str
    outcome: str | None
    """None when the desktop never reported one."""
    audio_ms: int
    finish_ms: int
    """From the server hearing `stop` to the text being ready; excludes the mic flush."""


def save(connection: sqlite3.Connection, take: Take) -> None:
    with connection:
        connection.execute(
            "INSERT INTO takes (id, started_at, app, text, outcome, audio_ms, finish_ms)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                take.id,
                take.started_at.isoformat(),
                take.app,
                take.text,
                take.outcome,
                take.audio_ms,
                take.finish_ms,
            ),
        )


def recent(connection: sqlite3.Connection, limit: int = 50) -> list[Take]:
    rows = connection.execute(
        "SELECT * FROM takes ORDER BY started_at DESC LIMIT ?", (limit,)
    ).fetchall()
    return [Take(id, datetime.fromisoformat(started), *rest) for id, started, *rest in rows]


def forget_all(connection: sqlite3.Connection) -> None:
    """Forget every take: the user's Forget everything."""
    with transaction(connection):
        connection.execute("DELETE FROM takes")


FORGETTING = (
    Step(
        "Dictate takes",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_all(forgetting.database),
    ),
)
