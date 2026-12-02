"""The Rolodex's list of people to read (.scratch/rolodex-every-person/spec.md, decisions 2-4):
everyone on the user's mail and meetings (`rolodex_envelopes`) who wrote to the user, was written
to by the user or met them, the people last in touch first. Someone only ever on mail a third
party sent (an invitation's other guests, a machine's list of recipients) is no one to read:
RULES.md gives a page only to someone writing to the user as themselves, written to by them or in
a meeting with them.
A reading is given a batch of them with every thread and meeting they are on; once it ends, each
it gave a page or a `not kept` heading is read up to the newest item it was given, however many
of their threads it read (a page written from part of their mail is theirs), and the rest are
tried again, `TRIES` times at most, until something new comes from them (a reading that didn't
complete counts as no try). Someone the user said to forget (`rolodex_forgotten`) is on no list
and named beside no one else's meeting, and the user's own addresses (`own_addresses`) are never
on it."""

import json
import sqlite3
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from atlas.store import own_addresses
from atlas.store.db import transaction
from atlas.store.rolodex_forgotten import FORGOTTEN_HANDLES

TRIES = 3

# Someone waits to be read while something of theirs is newer than what was read, they aren't
# being read now, haven't run out of tries on it, are neither forgotten nor the user (an
# address of the user's own, the second parameter, as JSON, or a +tag of one), and wrote to the
# user, were written to by them or met them; mail of theirs filed under a services tab (a CRM's
# sequence, a payment service's receipt) counts as their writing only once the user wrote to them.
_WAITING = (
    "SELECT address, last_at FROM rolodex_to_read t WHERE last_at > read_upto"
    " AND given_to IS NULL AND NOT (tries >= ? AND last_at <= tries_upto)"
    f" AND address NOT IN ({FORGOTTEN_HANDLES})"
    " AND NOT EXISTS (SELECT 1 FROM json_each(?) WHERE value IN"
    f" (address, {own_addresses.UNTAGGED.format('address')}))"
    " AND EXISTS (SELECT 1 FROM rolodex_item_people p JOIN rolodex_items i"
    " ON i.connection_id = p.connection_id AND i.kind = p.kind AND i.item_id = p.item_id"
    " WHERE p.address = t.address"
    " AND (i.kind = 'meeting' OR i.from_user OR (p.role = 'from' AND NOT i.services_tab)))"
)


def _waiting_args(database: sqlite3.Connection) -> tuple[int, str]:
    return TRIES, json.dumps(sorted(own_addresses.of_the_user(database)))


@dataclass(frozen=True)
class Thread:
    """An email thread a person is on: its connection, id and subject, when it ran, and how many
    of its messages they are on."""

    connection_id: str
    thread: str
    subject: str
    first_at: float
    last_at: float
    messages: int


@dataclass(frozen=True)
class Meeting:
    """A meeting a person is on: when, its title, everyone else on it by name, and the person's
    answer to its invitation (`rolodex_envelopes.Item.responses`; "" when not known)."""

    connection_id: str
    at: float
    title: str
    others: tuple[str, ...]
    response: str


@dataclass(frozen=True)
class Person:
    """One person to read: their address, the name the mail gives them, when they were last in
    touch, and every thread and meeting they are on, newest first."""

    address: str
    name: str
    last_at: float
    threads: tuple[Thread, ...]
    meetings: tuple[Meeting, ...]


def waiting(database: sqlite3.Connection, connection_id: str | None = None) -> int:
    """How many people are waiting to be read; with `connection_id`, those on its items."""
    if connection_id is None:
        query, args = f"SELECT count(*) FROM ({_WAITING})", _waiting_args(database)
    else:
        query = (
            f"SELECT count(*) FROM ({_WAITING}) w WHERE EXISTS (SELECT 1 FROM rolodex_item_people"
            " p WHERE p.address = w.address AND p.connection_id = ?)"
        )
        args = (*_waiting_args(database), connection_id)
    return int(database.execute(query, args).fetchone()[0])


def being_read(database: sqlite3.Connection, connection_id: str | None = None) -> int:
    """How many people a reading was given and hasn't settled yet; with `connection_id`, those on
    its items. They wait no more, and aren't read yet either."""
    query = "SELECT count(*) FROM rolodex_to_read t WHERE given_to IS NOT NULL"
    if connection_id is None:
        return int(database.execute(query).fetchone()[0])
    on_it = (
        " AND EXISTS (SELECT 1 FROM rolodex_item_people p WHERE p.address = t.address"
        " AND p.connection_id = ?)"
    )
    return int(database.execute(query + on_it, (connection_id,)).fetchone()[0])


def next_batch(database: sqlite3.Connection, *, people: int, threads: int) -> list[Person]:
    """The people to give the next reading: those last in touch first, up to `people` of them or
    `threads` threads among them, whichever comes first, and always at least one."""
    batch: list[Person] = []
    given = 0
    for address, last_at in database.execute(
        _WAITING + " ORDER BY last_at DESC, address", _waiting_args(database)
    ).fetchall():
        person = _person(database, address, last_at)
        if batch and (len(batch) >= people or given + len(person.threads) > threads):
            break
        batch.append(person)
        given += len(person.threads)
    return batch


def touched(
    database: sqlite3.Connection, addresses: Collection[str], *, new_at: float | None = None
) -> None:
    """Bring each address's newest item up to date from the envelopes kept; called inside the
    transaction that kept or took away their items. With `new_at` (what is new, caught up after
    the read back), someone whose newest item is newer than before is new then."""
    database.executemany(
        "INSERT INTO rolodex_to_read (address, last_at, kept_at) SELECT ?, coalesce((SELECT"
        " max(i.at) FROM rolodex_items i JOIN rolodex_item_people p ON p.connection_id ="
        " i.connection_id AND p.kind = i.kind AND p.item_id = i.item_id WHERE p.address = ?), 0),"
        " coalesce(?, 0) WHERE true ON CONFLICT (address) DO UPDATE SET last_at ="
        " excluded.last_at, kept_at = CASE WHEN ? IS NOT NULL AND excluded.last_at >"
        " rolodex_to_read.last_at THEN excluded.kept_at ELSE rolodex_to_read.kept_at END",
        [(address, address, new_at, new_at) for address in addresses],
    )


def new_between(database: sqlite3.Connection, after: float, upto: float) -> bool:
    """Whether someone waiting to be read had something new kept after `after`, up to `upto`:
    kept by then, or kept since but sent or held by then (the look after `upto` found it)."""
    row = database.execute(
        f"SELECT 1 FROM ({_WAITING}) w JOIN rolodex_to_read t ON t.address = w.address"
        " WHERE t.kept_at > ? AND min(t.kept_at, t.last_at) <= ? LIMIT 1",
        (*_waiting_args(database), after, upto),
    ).fetchone()
    return row is not None


def left_waiting(database: sqlite3.Connection, upto: float) -> bool:
    """Whether someone waiting to be read had something new kept up to `upto` that no reading
    that completed was handed: left beyond a full batch, or by a reading that didn't complete."""
    row = database.execute(
        f"SELECT 1 FROM ({_WAITING}) w JOIN rolodex_to_read t ON t.address = w.address"
        " WHERE t.kept_at > 0 AND t.kept_at <= ?"
        " AND NOT (t.tries > 0 AND t.tries_upto >= t.last_at) LIMIT 1",
        (*_waiting_args(database), upto),
    ).fetchone()
    return row is not None


def give(
    database: sqlite3.Connection, reading: str, people: Sequence[Person], *, log_headings: int
) -> None:
    """The people given to `reading`, with the threads given for each, when log.md had
    `log_headings` headings."""
    with transaction(database):
        for person in people:
            given = json.dumps([[t.connection_id, t.thread] for t in person.threads])
            database.execute(
                "INSERT INTO rolodex_to_read (address, given_to, given, given_upto, given_log)"
                " VALUES (?, ?, ?, ?, ?) ON CONFLICT (address) DO UPDATE SET"
                " given_to = excluded.given_to, given = excluded.given,"
                " given_upto = excluded.given_upto, given_log = excluded.given_log",
                (person.address, reading, given, person.last_at, log_headings),
            )


def given_to(database: sqlite3.Connection, reading: str) -> list[str]:
    """The addresses given to `reading` and not settled yet."""
    rows = database.execute(
        "SELECT address FROM rolodex_to_read WHERE given_to = ? ORDER BY address", (reading,)
    )
    return [address for (address,) in rows]


def log_given(database: sqlite3.Connection, reading: str) -> int:
    """How many headings log.md had when `reading` was given its people."""
    row = database.execute(
        "SELECT min(given_log) FROM rolodex_to_read WHERE given_to = ?", (reading,)
    ).fetchone()
    return int(row[0] or 0)


def readings_given(database: sqlite3.Connection) -> list[str]:
    rows = database.execute(
        "SELECT DISTINCT given_to FROM rolodex_to_read WHERE given_to IS NOT NULL"
    )
    return [reading for (reading,) in rows]


def thread_read(
    database: sqlite3.Connection, task_id: str, connection_id: str, thread_id: str
) -> None:
    """Note a thread a Rolodex reading read: how far it got, for the developer to read."""
    with transaction(database):
        database.execute(
            "INSERT OR IGNORE INTO rolodex_threads_read (task_id, connection_id, thread_id)"
            " VALUES (?, ?, ?)",
            (task_id, connection_id, thread_id),
        )


def settle(
    database: sqlite3.Connection,
    reading: str,
    kept: Collection[str],
    not_kept: Collection[str],
    *,
    tried: bool = True,
) -> None:
    """Settle everyone given to `reading`: read up to what it was given when they are `kept` (a
    page holds them) or `not_kept` (log.md says so), from however much of their mail it read;
    one try more otherwise, unless not `tried` (the reading didn't complete, one that ended
    before its first model call among them), which only gives them back to the list."""
    with transaction(database):
        for address, upto in database.execute(
            "SELECT address, given_upto FROM rolodex_to_read WHERE given_to = ?",
            (reading,),
        ).fetchall():
            outcome = "kept" if address in kept else "not_kept" if address in not_kept else None
            if outcome is not None:
                database.execute(
                    "UPDATE rolodex_to_read SET read_upto = given_upto, outcome = ?,"
                    " given_to = NULL, tries = 0 WHERE address = ?",
                    (outcome, address),
                )
                continue
            if not tried:
                database.execute(
                    "UPDATE rolodex_to_read SET given_to = NULL WHERE address = ?", (address,)
                )
                continue
            database.execute(
                "UPDATE rolodex_to_read SET given_to = NULL, tries = CASE WHEN tries_upto < ?"
                " THEN 1 ELSE tries + 1 END, tries_upto = ? WHERE address = ?",
                (upto, upto, address),
            )


def _person(database: sqlite3.Connection, address: str, last_at: float) -> Person:
    threads = tuple(
        Thread(connection_id, thread, subject, first_at, last_at_, count)
        for connection_id, thread, subject, first_at, last_at_, count in database.execute(
            "SELECT i.connection_id, i.thread, i.subject, min(i.at), max(i.at), count(*)"
            " FROM rolodex_items i JOIN rolodex_item_people p ON p.connection_id ="
            " i.connection_id AND p.kind = i.kind AND p.item_id = i.item_id"
            " WHERE p.address = ? AND i.kind = 'email' GROUP BY i.connection_id, i.thread"
            " ORDER BY max(i.at) DESC",
            (address,),
        )
    )
    # One meeting on two of the user's calendars (the same title at the same time) is one.
    held: dict[tuple[str, float], Meeting] = {}
    for meeting in (
        Meeting(connection_id, at, title, tuple(others.split("\x1f")) if others else (), response)
        for connection_id, at, title, others, response in database.execute(
            "SELECT i.connection_id, i.at, i.subject, (SELECT group_concat(CASE WHEN o.name != ''"
            " THEN o.name ELSE o.address END, char(31)) FROM rolodex_item_people o WHERE"
            " o.connection_id = i.connection_id AND o.kind = i.kind AND o.item_id = i.item_id"
            f" AND o.address != p.address AND o.address NOT IN ({FORGOTTEN_HANDLES})),"
            " p.response FROM rolodex_items i JOIN rolodex_item_people p ON"
            " p.connection_id = i.connection_id AND p.kind = i.kind AND p.item_id = i.item_id"
            " WHERE p.address = ? AND i.kind = 'meeting' ORDER BY i.at DESC",
            (address,),
        )
    ):
        held.setdefault((meeting.title, meeting.at), meeting)
    meetings = tuple(held.values())
    # A header's name that is itself an address ("bob@x.com" <bob@x.com>) names nobody.
    name = database.execute(
        "SELECT name FROM rolodex_item_people WHERE address = ? AND name != ''"
        " AND instr(name, '@') = 0 GROUP BY name ORDER BY count(*) DESC LIMIT 1",
        (address,),
    ).fetchone()
    return Person(address, name[0] if name else "", last_at, threads, meetings)


def forget_all(database: sqlite3.Connection) -> None:
    """Forget the list of people to read and the threads each reading read: the user's Forget
    everything."""
    with transaction(database):
        database.execute("DELETE FROM rolodex_to_read")
        database.execute("DELETE FROM rolodex_threads_read")
