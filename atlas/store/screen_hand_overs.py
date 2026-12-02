"""Each chat's hand-over: its cloud computer given to the user, from Take over or Send it myself
until their Hand back (Grok Bot's pending hand-over, which its server keeps in the agent's live
state): whether they hold the computer now and the task they took it for, and its asks, the
website cards whose pages they chose to send themselves, oldest first. The Hand back that ends
it, whatever it names, has Atlas check them all once (`api.screen_control.hand_back`).
Kept in the profile, so an engine restart loses neither who holds the Screen nor what its Hand
back wakes (docs/adr/2026-11-11-the-hand-over-is-kept-in-the-profile.md)."""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from atlas.store.db import transaction

# Why a website card the user chose to send themselves was set aside, as its `problem`: the mark
# its outcome and the Hand back's wake know it by.
DOING_IT_YOURSELF = (
    "The user chose to send it themselves on the Screen: Atlas didn't send it, and mustn't send "
    "it again."
)


@dataclass(frozen=True)
class HandOver:
    holding: bool = False
    task_id: str | None = None
    asks: tuple[str, ...] = ()

    @property
    def ask(self) -> str | None:
        """The name its Hand back carries: the card the user chose to send themselves last."""
        return self.asks[-1] if self.asks else None


def of_session(database: sqlite3.Connection, session_id: str) -> HandOver | None:
    row = database.execute(
        "SELECT holding,task_id,asks FROM screen_hand_overs WHERE session_id=?", (session_id,)
    ).fetchone()
    return _hand_over(row) if row else None


def taken(database: sqlite3.Connection, session_id: str, task_id: str | None) -> None:
    """The user took `session_id`'s cloud computer for `task_id`: its hand-over opens, or the one
    open keeps its asks. A chat not stored yet (made, no message sent) holds no card and can't be
    opened again, so it keeps no hand-over: who holds the computer is still told live
    (`computer.update`'s `held_by`)."""
    with transaction(database):
        database.execute(
            "INSERT INTO screen_hand_overs(session_id,holding,task_id) SELECT ?,1,? "
            "WHERE EXISTS (SELECT 1 FROM sessions WHERE id=?) "
            "ON CONFLICT(session_id) DO UPDATE SET holding=1,task_id=excluded.task_id",
            (session_id, task_id, session_id),
        )


def send_it_myself(database: sqlite3.Connection, session_id: str, card_id: str) -> None:
    """The user chose to send website card `card_id`'s page themselves on `session_id`'s cloud
    computer: its hand-over asks for it beside the cards it asks for already, whichever of this
    and their Take over came first."""
    with transaction(database):
        asks = (of_session(database, session_id) or HandOver()).asks
        database.execute(
            "INSERT INTO screen_hand_overs(session_id,holding,asks) VALUES(?,0,?) "
            "ON CONFLICT(session_id) DO UPDATE SET asks=excluded.asks",
            (session_id, json.dumps([*asks, card_id] if card_id not in asks else asks)),
        )


def handed_back(database: sqlite3.Connection, session_id: str) -> HandOver | None:
    """The user gave `session_id`'s cloud computer back: its hand-over ends, and is returned
    once, to the Hand back that ended it."""
    with transaction(database):
        row = database.execute(
            "DELETE FROM screen_hand_overs WHERE session_id=? RETURNING holding,task_id,asks",
            (session_id,),
        ).fetchone()
    return _hand_over(row) if row else None


def asked(database: sqlite3.Connection, task_id: str, names: Sequence[str]) -> str | None:
    """The arguments of `task_id`'s latest completed Take over call, by any of the `names` the
    tool has had; None for none. Its steps' results are never read: a card's first read can't
    afford them (tests/api/test_first_read_budgets.py)."""
    row = database.execute(
        "SELECT arguments FROM task_steps WHERE task_id=? AND status='completed' "
        f"AND name IN ({','.join('?' * len(names))}) ORDER BY rowid DESC LIMIT 1",
        (task_id, *names),
    ).fetchone()
    return row[0] if row else None


def _hand_over(row: tuple[int, str | None, str]) -> HandOver:
    holding, task_id, asks = row
    return HandOver(holding=bool(holding), task_id=task_id, asks=tuple(json.loads(asks)))
