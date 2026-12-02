"""A guest's free week as this profile knows it, the asks Atlas makes in it, and what the user
tells Esoteria (docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md).

The profile can't read the gateway's Accounts store, so the builder writes the week here
(`set_week`, through `atlas guest-week` as the profile's user) once the guest's Atlas is built,
and again when they pay. What the user said, Tell us (`tell_us`) and their first reply in the ask's
chat after each ask (`said`), and how they used Atlas (`use`) are read by the builder as root,
read-only, without migrating or writing, so each read here takes only a connection.
"""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction
from atlas.user_feedback import FeedbackKind, Said

DAY = 86_400.0
# The days of the week Atlas asks on: day 2 what they tried and what was confusing, day 6
# whether they'd pay to keep it.
type AskDay = Literal[2, 6]
ASK_DAYS: tuple[AskDay, ...] = (2, 6)


@dataclass(frozen=True)
class GuestWeek:
    started_at: float
    paid_at: float | None


@dataclass(frozen=True)
class Ask:
    day: AskDay
    # None once the chat it was asked in is deleted.
    session_id: str | None
    asked_at: float


@dataclass(frozen=True)
class GuestUse:
    """Whether Gmail is connected, and when the user last wrote to Atlas themselves."""

    gmail: bool
    last_wrote_at: float | None


def set_week(database: sqlite3.Connection, *, started_at: float, paid_at: float | None) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO guest_week (id, started_at, paid_at) VALUES (1, ?, ?)"
            " ON CONFLICT (id) DO UPDATE SET started_at = excluded.started_at,"
            " paid_at = excluded.paid_at",
            (started_at, paid_at),
        )


def week(database: sqlite3.Connection) -> GuestWeek | None:
    row = database.execute("SELECT started_at, paid_at FROM guest_week WHERE id = 1").fetchone()
    return GuestWeek(row[0], row[1]) if row else None


def asked(database: sqlite3.Connection, day: AskDay, session_id: str | None, *, now: float) -> bool:
    """The ask of `day` was made in `session_id` (None: let go unasked), once; whether this was
    that once."""
    cursor = database.execute(
        "INSERT INTO guest_asks (day, session_id, asked_at) VALUES (?, ?, ?)"
        " ON CONFLICT (day) DO NOTHING",
        (day, session_id, now),
    )
    return cursor.rowcount > 0


def asks(database: sqlite3.Connection) -> dict[AskDay, Ask]:
    rows = database.execute("SELECT day, session_id, asked_at FROM guest_asks").fetchall()
    return {row[0]: Ask(row[0], row[1], row[2]) for row in rows}


def tell_us(database: sqlite3.Connection, words: str, *, now: float) -> int:
    """Keep what the user wrote in Tell us; its id."""
    cursor = database.execute(
        "INSERT INTO feedback (words, said_at) VALUES (?, ?)", (words.strip(), now)
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


# A message the user wrote themselves: not Atlas's own words for the model (a hidden wake).
_THE_USERS = (
    "role = 'user' AND summary = 0"
    " AND coalesce(json_extract(display_metadata, '$.from_atlas'), 0) = 0"
)


def said(database: sqlite3.Connection) -> list[Said]:
    """Everything the user told Esoteria, oldest first: each Tell us, and the first message they
    wrote in an ask's chat after it was asked (and before the next ask there)."""
    found = [
        Said(f"tell-us:{row[0]}", "tell-us", row[1], row[2])
        for row in database.execute("SELECT id, words, said_at FROM feedback")
    ]
    made = sorted(asks(database).values(), key=lambda ask: ask.asked_at)
    for at, ask in enumerate(made):
        if ask.session_id is None:
            continue
        later = [then.asked_at for then in made[at + 1 :] if then.session_id == ask.session_id]
        row = database.execute(
            f"SELECT id, content, created_at FROM messages WHERE session_id = ? AND {_THE_USERS}"
            " AND created_at >= ? AND created_at < ? ORDER BY created_at, id LIMIT 1",
            (ask.session_id, ask.asked_at, later[0] if later else float("inf")),
        ).fetchone()
        if row is not None:
            kind: FeedbackKind = "day-2" if ask.day == 2 else "day-6"
            found.append(Said(f"{kind}:{row[0]}", kind, row[1], row[2]))
    return sorted(found, key=lambda each: (each.said_at, each.key))


def use(database: sqlite3.Connection) -> GuestUse:
    gmail = database.execute(
        "SELECT 1 FROM connections WHERE provider = 'google' AND scopes LIKE '%gmail%' LIMIT 1"
    ).fetchone()
    last = database.execute(f"SELECT max(created_at) FROM messages WHERE {_THE_USERS}").fetchone()
    return GuestUse(gmail=gmail is not None, last_wrote_at=last[0])
