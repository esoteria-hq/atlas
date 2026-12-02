"""The tries of checked sends (GLOSSARY.md): which approved cards went out as a send Atlas checks
before asking, when each one's latest try began and ended, what a calendar change touches as it
stood before the card's first try, and whether Atlas still checks whether it went
(`approvals.checked_sends`): only a card with a try here can be looked for at the provider."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from atlas.store.db import transaction


@dataclass(frozen=True)
class LatestTry:
    """A checked send's latest try: when it began, when it ended (Atlas stopped waiting for its
    answer; None while it is under way, or when the engine stopped during it), whether Atlas
    couldn't tell whether it went, so the user is asked, the meeting a calendar update,
    cancel or answer changes as it stood before the card's first try (None for any other send,
    and when Atlas couldn't read it then), and whether the provider refused it outright, so it
    took nothing."""

    tried_at: float
    ended_at: float | None
    asks_user: bool
    before: dict[str, Any] | None = None
    refused: bool = False


def tried(
    database: sqlite3.Connection,
    card_id: str,
    *,
    now: float,
    before: dict[str, Any] | None = None,
) -> None:
    """Record that a try of the card's checked send begins now. `before` is kept from the card's
    first try only: a later try leaves what the first one saw."""
    with transaction(database):
        database.execute(
            "INSERT INTO checked_tries(card_id, tried_at, before_try) VALUES(?, ?, ?)"
            " ON CONFLICT(card_id) DO UPDATE SET tried_at = excluded.tried_at, ended_at = NULL,"
            " asks_user = 0, refused = 0",
            (card_id, now, None if before is None else json.dumps(before)),
        )


def ended(database: sqlite3.Connection, card_id: str, *, now: float) -> None:
    """Record that the card's latest try had ended by `now`, unless its end is already known."""
    with transaction(database):
        database.execute(
            "UPDATE checked_tries SET ended_at = ? WHERE card_id = ? AND ended_at IS NULL",
            (now, card_id),
        )


def refused(database: sqlite3.Connection, card_id: str) -> None:
    """The provider refused the card's latest try outright: it took nothing."""
    with transaction(database):
        database.execute("UPDATE checked_tries SET refused = 1 WHERE card_id = ?", (card_id,))


def ask_user(database: sqlite3.Connection, card_id: str) -> None:
    """Atlas couldn't tell whether the card's latest try went: the user is asked."""
    with transaction(database):
        database.execute("UPDATE checked_tries SET asks_user = 1 WHERE card_id = ?", (card_id,))


def find(database: sqlite3.Connection, card_id: str) -> LatestTry | None:
    """The card's latest try; None for a card that never had one."""
    row = database.execute(
        "SELECT tried_at, ended_at, asks_user, before_try, refused FROM checked_tries"
        " WHERE card_id = ?",
        (card_id,),
    ).fetchone()
    if row is None:
        return None
    return LatestTry(
        float(row[0]),
        None if row[1] is None else float(row[1]),
        bool(row[2]),
        None if row[3] is None else json.loads(row[3]),
        bool(row[4]),
    )


def checking(database: sqlite3.Connection, card_ids: list[str]) -> set[str]:
    """Those of `card_ids` Atlas is checking on, so the user isn't asked about them: an unknown
    one it hasn't given up telling about, and one tried again that waits on whether its last try
    went (`sending` while that try has ended)."""
    if not card_ids:
        return set()
    places = ",".join("?" for _ in card_ids)
    rows = database.execute(
        "SELECT t.card_id FROM checked_tries t JOIN approvals a ON a.id = t.card_id"
        f" WHERE t.card_id IN ({places}) AND ((a.status = 'unknown' AND t.asks_user = 0)"
        " OR (a.status = 'sending' AND t.ended_at IS NOT NULL))",
        card_ids,
    ).fetchall()
    return {str(row[0]) for row in rows}


def unknown(database: sqlite3.Connection) -> list[str]:
    """The checked sends whose outcome is still unknown, oldest try first."""
    return [
        str(row[0])
        for row in database.execute(
            "SELECT t.card_id FROM checked_tries t JOIN approvals a ON a.id = t.card_id"
            " WHERE a.status = 'unknown' ORDER BY t.tried_at"
        )
    ]
