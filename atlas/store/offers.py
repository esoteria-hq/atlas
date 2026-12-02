"""Times the rep offered by email (Find a time's "Offer these times"): each offer's email card, its
times, the guest the rep named to choose for the group (if any), the thread once the email went,
the replies already read (so a run reads them all again only once a new one comes), and how it
ended. The engine's
`calendar.offers` job follows the open ones every 15 minutes, and rests while there are none
until a new offer makes it due. An offer is followed for 14 days."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from atlas.store.db import transaction

JOB = "calendar.offers"
# When the resting job would run next: never, until an offer makes it due.
RESTING = 253402300799.0
FOLLOWED_FOR = timedelta(days=14)

type Ended = Literal["picked", "expired", "not_sent"]


@dataclass(frozen=True)
class Offer:
    id: str
    session_id: str
    connection_id: str
    card_id: str
    guests: list[str]
    blocks: list[tuple[datetime, datetime]]
    duration_minutes: int
    title: str
    created_at: float
    expires_at: float
    thread_id: str | None
    seen: list[str]
    booking_card_id: str | None
    ended: Ended | None
    # The guest who may choose the time for everyone, when the rep named one.
    decides_for_group: str | None


_COLUMNS = (
    "id, session_id, connection_id, card_id, guests, blocks, duration_minutes, title, created_at,"
    " expires_at, thread_id, seen, booking_card_id, ended, decides_for_group"
)


def record(
    database: sqlite3.Connection,
    *,
    session_id: str,
    connection_id: str,
    card_id: str,
    guests: list[str],
    blocks: list[tuple[datetime, datetime]],
    duration_minutes: int,
    title: str,
    now: float,
    decides_for_group: str | None = None,
) -> Offer:
    """A new open offer, followed until it is picked or 14 days pass; the job is made due."""
    offer_id = uuid.uuid4().hex
    shown = [{"start": start.isoformat(), "end": end.isoformat()} for start, end in blocks]
    with transaction(database):
        database.execute(
            f"INSERT INTO offers ({_COLUMNS}) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '[]',"
            " NULL, NULL, ?)",
            (
                offer_id,
                session_id,
                connection_id,
                card_id,
                json.dumps(guests),
                json.dumps(shown),
                duration_minutes,
                title,
                now,
                now + FOLLOWED_FOR.total_seconds(),
                decides_for_group,
            ),
        )
        database.execute(
            "UPDATE jobs SET next_run_at = MIN(next_run_at, ?) WHERE id = ?", (now, JOB)
        )
    found = find(database, offer_id)
    assert found is not None
    return found


def find(database: sqlite3.Connection, offer_id: str) -> Offer | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM offers WHERE id = ?", (offer_id,)).fetchone()
    return None if row is None else _offer(row)


def open_offers(database: sqlite3.Connection) -> list[Offer]:
    """Every offer still followed, oldest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM offers WHERE ended IS NULL ORDER BY created_at, rowid"
    ).fetchall()
    return [_offer(row) for row in rows]


def found_thread(database: sqlite3.Connection, offer_id: str, thread_id: str) -> None:
    with transaction(database):
        database.execute("UPDATE offers SET thread_id = ? WHERE id = ?", (thread_id, offer_id))


def read(database: sqlite3.Connection, offer_id: str, message_ids: list[str]) -> None:
    """The replies `message_ids` were read: they are read again only beside a new one."""
    with transaction(database):
        (seen,) = database.execute("SELECT seen FROM offers WHERE id = ?", (offer_id,)).fetchone()
        merged = list(dict.fromkeys([*json.loads(seen), *message_ids]))
        database.execute("UPDATE offers SET seen = ? WHERE id = ?", (json.dumps(merged), offer_id))


def picked(database: sqlite3.Connection, offer_id: str, booking_card_id: str) -> None:
    """The guest picked a time and its booking card waits: the offer is no longer followed, so
    it books once."""
    with transaction(database):
        database.execute(
            "UPDATE offers SET booking_card_id = ?, ended = 'picked' WHERE id = ?",
            (booking_card_id, offer_id),
        )


def end(database: sqlite3.Connection, offer_id: str, why: Ended) -> None:
    with transaction(database):
        database.execute(
            "UPDATE offers SET ended = ? WHERE id = ? AND ended IS NULL", (why, offer_id)
        )


def unreadable(database: sqlite3.Connection, offer_id: str, now: float) -> float:
    """The offer's thread failed to read now: since when it has failed in a row."""
    with transaction(database):
        database.execute(
            "UPDATE offers SET unread_since = COALESCE(unread_since, ?) WHERE id = ?",
            (now, offer_id),
        )
        (since,) = database.execute(
            "SELECT unread_since FROM offers WHERE id = ?", (offer_id,)
        ).fetchone()
    return float(since)


def readable(database: sqlite3.Connection, offer_id: str) -> bool:
    """The offer's thread read again: whether it had been failing."""
    with transaction(database):
        return bool(
            database.execute(
                "UPDATE offers SET unread_since = NULL WHERE id = ? AND unread_since IS NOT NULL",
                (offer_id,),
            ).rowcount
        )


def rest_while_idle(database: sqlite3.Connection) -> None:
    """Let the job rest when no offer is open; an offer made meanwhile keeps it due, as this is
    one statement."""
    with transaction(database):
        database.execute(
            "UPDATE jobs SET next_run_at = ? WHERE id = ?"
            " AND NOT EXISTS (SELECT 1 FROM offers WHERE ended IS NULL)",
            (RESTING, JOB),
        )


def _offer(row: tuple[object, ...]) -> Offer:
    (
        offer_id,
        session_id,
        connection_id,
        card_id,
        guests,
        blocks,
        duration,
        title,
        created_at,
        expires_at,
        thread_id,
        seen,
        booking,
        ended,
        decider,
    ) = row
    return Offer(
        id=str(offer_id),
        session_id=str(session_id),
        connection_id=str(connection_id),
        card_id=str(card_id),
        guests=list(json.loads(str(guests))),
        blocks=[
            (datetime.fromisoformat(b["start"]), datetime.fromisoformat(b["end"]))
            for b in json.loads(str(blocks))
        ],
        duration_minutes=int(str(duration)),
        title=str(title),
        created_at=float(str(created_at)),
        expires_at=float(str(expires_at)),
        thread_id=None if thread_id is None else str(thread_id),
        seen=list(json.loads(str(seen))),
        booking_card_id=None if booking is None else str(booking),
        ended=None if ended is None else ended,  # pyright: ignore[reportArgumentType] - the column only ever holds an Ended value
        decides_for_group=None if decider is None else str(decider),
    )
