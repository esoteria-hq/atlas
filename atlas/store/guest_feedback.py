"""A guest's free week as this profile knows it, the asks Atlas makes in it, and what the user
tells Esoteria
(docs/adr/2026-11-25-a-guests-feedback-reaches-the-developer-through-the-builder.md)."""

import sqlite3
from dataclasses import dataclass
from typing import Literal

from atlas.store.db import transaction
from atlas.user_feedback import FeedbackKind, Said

DAY = 86_400.0
type AskDay = Literal[2, 6]
ASK_DAYS: tuple[AskDay, ...] = (2, 6)


@dataclass(frozen=True)
class GuestWeek:
    started_at: float
    paid_at: float | None


@dataclass(frozen=True)
class Ask:
    day: AskDay
    session_id: str | None
    asked_at: float


@dataclass(frozen=True)
class GuestUse:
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


def tell_us(
    database: sqlite3.Connection,
    words: str,
    *,
    now: float,
    diagnostics_id: str | None = None,
) -> int:
    cursor = database.execute(
        "INSERT INTO feedback (words, said_at, diagnostics_id) VALUES (?, ?, ?)",
        (words.strip(), now, diagnostics_id),
    )
    assert cursor.lastrowid is not None
    return cursor.lastrowid


_THE_USERS = (
    "role = 'user' AND summary = 0"
    " AND coalesce(json_extract(display_metadata, '$.from_atlas'), 0) = 0"
)


def said(database: sqlite3.Connection) -> list[Said]:
    """Everything the user told Esoteria, oldest first: each Tell us, and their first message in an
    ask's chat after it was asked."""
    found = [
        Said(f"tell-us:{row[0]}", "tell-us", row[1], row[2], row[3])
        for row in database.execute("SELECT id, words, said_at, diagnostics_id FROM feedback")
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
