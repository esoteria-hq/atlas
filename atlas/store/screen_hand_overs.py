"""Each chat's hand-over: its cloud computer given to the user, from Take over or Send it myself
until their Hand back, kept in the profile
(docs/adr/2026-11-11-the-hand-over-is-kept-in-the-profile.md)."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.store.db import transaction

DOING_IT_YOURSELF = (
    "The user chose to send it themselves on the Screen: Atlas didn't send it, and mustn't send "
    "it again."
)

EXPIRES_AFTER = 24 * 60 * 60.0


@dataclass(frozen=True)
class HandOver:
    holding: bool = False
    task_id: str | None = None
    asks: tuple[str, ...] = ()
    opened_at: float = 0.0

    @property
    def ask(self) -> str | None:
        return self.asks[-1] if self.asks else None


def of_session(database: sqlite3.Connection, session_id: str) -> HandOver | None:
    row = database.execute(
        "SELECT holding,task_id,asks,opened_at FROM screen_hand_overs WHERE session_id=?",
        (session_id,),
    ).fetchone()
    return _hand_over(row) if row else None


def holding(database: sqlite3.Connection) -> list[tuple[str, HandOver]]:
    """Each chat whose cloud computer the user holds now, with its hand-over."""
    return [
        (session_id, _hand_over((holding, task_id, asks, opened_at)))
        for session_id, holding, task_id, asks, opened_at in database.execute(
            "SELECT session_id,holding,task_id,asks,opened_at FROM screen_hand_overs "
            "WHERE holding=1"
        )
    ]


def expired(
    database: sqlite3.Connection, *, now: float, after: float = EXPIRES_AFTER
) -> list[tuple[str, HandOver]]:
    """Each hand-over opened at least `after` seconds before `now`, oldest first."""
    return [
        (session_id, _hand_over((holding, task_id, asks, opened_at)))
        for session_id, holding, task_id, asks, opened_at in database.execute(
            "SELECT session_id,holding,task_id,asks,opened_at FROM screen_hand_overs "
            "WHERE opened_at>0 AND opened_at<=? ORDER BY opened_at,session_id",
            (now - after,),
        )
    ]


def taken(
    database: sqlite3.Connection, session_id: str, task_id: str | None, *, now: float
) -> None:
    """The user took `session_id`'s cloud computer for `task_id`: its hand-over opens, or the open
    one keeps its asks. A chat not stored yet keeps no hand-over."""
    with transaction(database):
        database.execute(
            "INSERT INTO screen_hand_overs(session_id,holding,task_id,opened_at) SELECT ?,1,?,? "
            "WHERE EXISTS (SELECT 1 FROM sessions WHERE id=?) "
            "ON CONFLICT(session_id) DO UPDATE SET holding=1,task_id=excluded.task_id,"
            "opened_at=excluded.opened_at",
            (session_id, task_id, now, session_id),
        )


def send_it_myself(
    database: sqlite3.Connection, session_id: str, card_id: str, *, now: float
) -> None:
    """The user chose to send website card `card_id`'s page themselves on `session_id`'s cloud
    computer: its hand-over adds it to its asks, whether or not their Take over came first."""
    with transaction(database):
        asks = (of_session(database, session_id) or HandOver()).asks
        database.execute(
            "INSERT INTO screen_hand_overs(session_id,holding,asks,opened_at) VALUES(?,0,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET asks=excluded.asks,"
            "opened_at=CASE WHEN screen_hand_overs.opened_at>0 "
            "THEN screen_hand_overs.opened_at ELSE excluded.opened_at END",
            (session_id, json.dumps([*asks, card_id] if card_id not in asks else asks), now),
        )


def handed_back(database: sqlite3.Connection, session_id: str) -> HandOver | None:
    """The user gave `session_id`'s cloud computer back: its hand-over ends, and is returned
    once, to the Hand back that ended it."""
    with transaction(database):
        row = database.execute(
            "DELETE FROM screen_hand_overs WHERE session_id=? "
            "RETURNING holding,task_id,asks,opened_at",
            (session_id,),
        ).fetchone()
    return _hand_over(row) if row else None


@dataclass(frozen=True)
class TakeOverCall:
    call_id: str
    arguments: str


def asked(database: sqlite3.Connection, task_id: str, names: Sequence[str]) -> TakeOverCall | None:
    """`task_id`'s latest completed Take over call, by any of the `names` the tool has had; None
    for none."""
    row = database.execute(
        "SELECT call_id,arguments FROM task_steps WHERE task_id=? AND status='completed' "
        f"AND name IN ({','.join('?' * len(names))}) ORDER BY rowid DESC LIMIT 1",
        (task_id, *names),
    ).fetchone()
    return TakeOverCall(row[0], row[1]) if row else None


def _hand_over(row: tuple[int, str | None, str, float]) -> HandOver:
    holding, task_id, asks, opened_at = row
    return HandOver(
        holding=bool(holding),
        task_id=task_id,
        asks=tuple(json.loads(asks)),
        opened_at=float(opened_at),
    )
