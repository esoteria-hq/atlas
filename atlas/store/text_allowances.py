"""Which texts from the user's Mac may go with no card (GLOSSARY: Allowed recipients;
docs/adr/2026-10-29-auto-review-checks-actions-under-a-code-floor.md, 2026-11-03): the people the
user pressed Always allow for on a text card, each kept until they remove them in Settings, the
Always allow a text card carries until its text settles, and the Text anyone without asking switch,
off until the user turns it on."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.phone_numbers import handle as canonical_handle
from atlas.store.db import transaction

# What became of the person a text card's Always allow carried: "on_send" while the text goes,
# then "added" once it went, or "not_sent" when it didn't.
type ChoiceOutcome = Literal["on_send", "added", "not_sent"]


@dataclass(frozen=True)
class AllowedRecipient:
    handle: str
    name: str
    allowed_at: float


def allowed(database: sqlite3.Connection, handle: str) -> bool:
    """Whether a text to `handle` (a phone number or email) may go with no card."""
    found = database.execute(
        "SELECT 1 FROM allowed_recipients WHERE handle=?", (canonical_handle(handle),)
    )
    return found.fetchone() is not None


def listed(database: sqlite3.Connection) -> list[AllowedRecipient]:
    """Every allowed recipient, by name."""
    return [
        AllowedRecipient(handle, name, allowed_at)
        for handle, name, allowed_at in database.execute(
            "SELECT handle, name, allowed_at FROM allowed_recipients ORDER BY name COLLATE NOCASE"
        )
    ]


def remove(database: sqlite3.Connection, handle: str) -> bool:
    """The user removed `handle`: their texts ask again. False when they weren't allowed."""
    with transaction(database):
        gone = database.execute("DELETE FROM allowed_recipients WHERE handle=?", (handle,))
    return gone.rowcount > 0


def choose(
    database: sqlite3.Connection, card_id: str, handle: str, name: str, *, now: float
) -> None:
    """Always allow on the text card `card_id`: `handle` is added once its text went (`settle`)."""
    with transaction(database):
        database.execute(
            "INSERT INTO allowed_recipient_choices (card_id, handle, name, outcome, chosen_at)"
            " VALUES (?, ?, ?, 'on_send', ?) ON CONFLICT(card_id) DO UPDATE SET"
            " handle=excluded.handle, name=excluded.name, outcome='on_send',"
            " chosen_at=excluded.chosen_at",
            (card_id, canonical_handle(handle), name, now),
        )


def outcome(database: sqlite3.Connection, card_id: str) -> ChoiceOutcome | None:
    """What became of the person `card_id`'s Always allow carried; None when it carried none."""
    row = database.execute(
        "SELECT outcome FROM allowed_recipient_choices WHERE card_id=?", (card_id,)
    ).fetchone()
    return None if row is None else row[0]


def settle(database: sqlite3.Connection, card_id: str, *, sent: bool, now: float) -> bool:
    """Once `card_id`'s text settled: its person added when it went, dropped when it didn't. True
    when this settled it; False for a card that carried none, or one already settled."""
    with transaction(database):
        row = database.execute(
            "SELECT handle, name FROM allowed_recipient_choices"
            " WHERE card_id=? AND outcome='on_send'",
            (card_id,),
        ).fetchone()
        if row is None:
            return False
        database.execute(
            "UPDATE allowed_recipient_choices SET outcome=? WHERE card_id=?",
            ("added" if sent else "not_sent", card_id),
        )
        if sent:
            database.execute(
                "INSERT INTO allowed_recipients (handle, name, card_id, allowed_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(handle) DO UPDATE SET name=excluded.name,"
                " card_id=excluded.card_id, allowed_at=excluded.allowed_at",
                (row[0], row[1], card_id, now),
            )
    return True


def without_asking(database: sqlite3.Connection) -> bool:
    """Whether Text anyone without asking is on: every text clear of the floor goes with no card."""
    found = database.execute("SELECT 1 FROM text_sends_without_asking WHERE id=1")
    return found.fetchone() is not None


def set_without_asking(database: sqlite3.Connection, on: bool, *, now: float) -> None:
    with transaction(database):
        if on:
            database.execute(
                "INSERT INTO text_sends_without_asking (id, turned_on_at) VALUES (1, ?)"
                " ON CONFLICT(id) DO NOTHING",
                (now,),
            )
        else:
            database.execute("DELETE FROM text_sends_without_asking")
