"""The envelopes of the user's mail and the meetings on their calendar, read for the Rolodex
(.scratch/rolodex-every-person/spec.md): each email's and meeting's who, when, subject and thread,
never a body, and how far each connection's mail and calendar is read. A part is read back
once to `reads_back_to`, newest first, then caught up on what is new; a connection made again
has its gap read back again, to the newest item already kept from it (all the way back when its
read back hadn't ended)."""

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from atlas.store import rolodex_to_read as to_read
from atlas.store.db import transaction

type Part = Literal["mail", "calendar"]
type ItemKind = Literal["email", "meeting"]
type Role = Literal["from", "to", "cc", "bcc", "organizer", "attendee"]
_KIND: dict[Part, ItemKind] = {"mail": "email", "calendar": "meeting"}


@dataclass(frozen=True)
class Item:
    """One email or meeting: its id, thread (a meeting's series), when, subject, its sender or
    organizer (and whether that is the user), and everyone on it but the user."""

    kind: ItemKind
    item_id: str
    thread: str
    at: float
    subject: str
    sender: str
    from_user: bool
    people: tuple[tuple[str, str, Role], ...]
    # An email filed under a tab for what services send (`MailHeaders.services_tab`).
    services_tab: bool = False
    # A meeting's people's answers to its invitation, by address: accepted, tentative, declined,
    # or needsAction for one who never answered (`Attendee.response`); an email's have none.
    responses: Mapping[str, str] = field(default_factory=dict[str, str])


@dataclass(frozen=True)
class EnvelopeRead:
    """How far one connection's mail or calendar is read."""

    connection_id: str
    part: Part
    connected_at: float
    reads_back_to: float
    reached: float | None
    cursor: str | None
    back_done: bool
    looked_at: float
    problem: str | None


def read_of(
    database: sqlite3.Connection,
    connection_id: str,
    part: Part,
    *,
    connected_at: float,
    reads_back_to: float,
) -> EnvelopeRead:
    """The part's read, begun when there is none, and begun again for a connection made since:
    back to the newest item already kept from it once it was read back, else as far back as a
    first read goes, as what is older was never reached."""
    found = _row(database, connection_id, part)
    if found is not None and found.connected_at == connected_at:
        return found
    if found is not None and found.back_done:
        newest = database.execute(
            "SELECT max(at) FROM rolodex_items WHERE connection_id = ? AND kind = ?",
            (connection_id, _KIND[part]),
        ).fetchone()[0]
        reads_back_to = newest if newest is not None else reads_back_to
    with transaction(database):
        database.execute(
            "INSERT INTO rolodex_envelope_reads (connection_id, part, connected_at,"
            " reads_back_to) VALUES (?, ?, ?, ?) ON CONFLICT (connection_id, part) DO UPDATE SET"
            " connected_at = excluded.connected_at, reads_back_to = excluded.reads_back_to,"
            " reached = NULL, cursor = NULL, back_done = 0, looked_at = 0, problem = NULL",
            (connection_id, part, connected_at, reads_back_to),
        )
    row = _row(database, connection_id, part)
    assert row is not None
    return row


def read_back(
    database: sqlite3.Connection,
    connection_id: str,
    part: Part,
    items: Sequence[Item],
    *,
    cursor: str | None,
    reached: float | None,
    done: bool,
    now: float,
    gone: Sequence[str] = (),
) -> None:
    """Keep a page of the read back and where the next starts, together; `done` after the last
    page, when what is new is next looked at from `now`. `gone`: the ids of meetings cancelled
    since they were kept, taken away."""
    with transaction(database):
        _keep(database, connection_id, items)
        _drop(database, connection_id, gone)
        database.execute(
            "UPDATE rolodex_envelope_reads SET cursor = ?, reached = CASE WHEN ? IS NULL THEN"
            " reached ELSE min(coalesce(reached, ?), ?) END, back_done = ?,"
            " looked_at = CASE WHEN ? THEN ? ELSE looked_at END, problem = NULL"
            " WHERE connection_id = ? AND part = ?",
            (cursor, reached, reached, reached, done, done, now, connection_id, part),
        )


def caught_up(
    database: sqlite3.Connection,
    connection_id: str,
    part: Part,
    items: Sequence[Item],
    *,
    now: float,
    gone: Sequence[str] = (),
) -> None:
    """Keep what is new, take away the meetings `gone` (cancelled), and note it was looked at
    `now`."""
    with transaction(database):
        _keep(database, connection_id, items, new_at=now)
        _drop(database, connection_id, gone)
        database.execute(
            "UPDATE rolodex_envelope_reads SET looked_at = ?, problem = NULL"
            " WHERE connection_id = ? AND part = ?",
            (now, connection_id, part),
        )


def problem(
    database: sqlite3.Connection, connection_id: str, part: Part, words: str, *, restart_page: bool
) -> None:
    """Note why the part couldn't be read; with `restart_page`, its read back starts its next
    page again from how far it reached."""
    with transaction(database):
        database.execute(
            "UPDATE rolodex_envelope_reads SET problem = ?,"
            " cursor = CASE WHEN ? AND part = 'mail' THEN NULL ELSE cursor END"
            " WHERE connection_id = ? AND part = ?",
            (words[:500], restart_page, connection_id, part),
        )


def newest(database: sqlite3.Connection, connection_id: str, part: Part) -> float | None:
    """When the newest item kept from this part is; None for none."""
    return database.execute(
        "SELECT max(at) FROM rolodex_items WHERE connection_id = ? AND kind = ?",
        (connection_id, _KIND[part]),
    ).fetchone()[0]


def reads(database: sqlite3.Connection) -> list[EnvelopeRead]:
    rows = database.execute("SELECT * FROM rolodex_envelope_reads ORDER BY rowid").fetchall()
    return [_read(row) for row in rows]


def _keep(
    database: sqlite3.Connection,
    connection_id: str,
    items: Sequence[Item],
    *,
    new_at: float | None = None,
) -> None:
    to_read.touched(database, _kept(database, connection_id, items), new_at=new_at)


def _kept(database: sqlite3.Connection, connection_id: str, items: Sequence[Item]) -> set[str]:
    for item in items:
        database.execute(
            "INSERT INTO rolodex_items (connection_id, kind, item_id, thread, at, subject,"
            " sender, from_user, services_tab) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO"
            " UPDATE SET thread = excluded.thread, at = excluded.at, subject = excluded.subject,"
            " sender = excluded.sender, from_user = excluded.from_user,"
            " services_tab = excluded.services_tab",
            (
                connection_id,
                item.kind,
                item.item_id,
                item.thread,
                item.at,
                item.subject,
                item.sender,
                item.from_user,
                item.services_tab,
            ),
        )
        database.execute(
            "DELETE FROM rolodex_item_people WHERE connection_id = ? AND kind = ? AND item_id = ?",
            (connection_id, item.kind, item.item_id),
        )
        database.executemany(
            "INSERT OR IGNORE INTO rolodex_item_people (connection_id, kind, item_id, address,"
            " name, role, response) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    connection_id,
                    item.kind,
                    item.item_id,
                    address,
                    name,
                    role,
                    item.responses.get(address, ""),
                )
                for address, name, role in item.people
            ],
        )
    return {address for item in items for address, _, _ in item.people}


def _drop(database: sqlite3.Connection, connection_id: str, meeting_ids: Sequence[str]) -> None:
    on = {
        address
        for meeting_id in meeting_ids
        for (address,) in database.execute(
            "SELECT address FROM rolodex_item_people WHERE connection_id = ? AND kind = 'meeting'"
            " AND item_id = ?",
            (connection_id, meeting_id),
        )
    }
    database.executemany(
        "DELETE FROM rolodex_items WHERE connection_id = ? AND kind = 'meeting' AND item_id = ?",
        [(connection_id, meeting_id) for meeting_id in meeting_ids],
    )
    to_read.touched(database, on)


def _row(database: sqlite3.Connection, connection_id: str, part: Part) -> EnvelopeRead | None:
    row = database.execute(
        "SELECT * FROM rolodex_envelope_reads WHERE connection_id = ? AND part = ?",
        (connection_id, part),
    ).fetchone()
    return _read(row) if row else None


def _read(row: tuple[object, ...]) -> EnvelopeRead:
    connection_id, part, connected_at, back_to, reached, cursor, done, looked_at, problem_ = row
    return EnvelopeRead(
        str(connection_id),
        part,  # pyright: ignore[reportArgumentType] - the column only ever holds a Part
        float(connected_at),  # pyright: ignore[reportArgumentType] - the column only ever holds a number
        float(back_to),  # pyright: ignore[reportArgumentType] - the column only ever holds a number
        None if reached is None else float(reached),  # pyright: ignore[reportArgumentType] - the column only ever holds a number
        None if cursor is None else str(cursor),
        bool(done),
        float(looked_at),  # pyright: ignore[reportArgumentType] - the column only ever holds a number
        None if problem_ is None else str(problem_),
    )


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every envelope kept and how far each connection is read, so the next read begins
    again from the start: the user's Forget everything."""
    with transaction(database):
        database.execute("DELETE FROM rolodex_item_people")
        database.execute("DELETE FROM rolodex_items")
        database.execute("DELETE FROM rolodex_envelope_reads")
