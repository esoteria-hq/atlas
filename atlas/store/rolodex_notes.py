"""Rolodex notes: what a run that may not change Rolodex pages heard about a person, company or
group (a Wake-up, a round, a routine's run, an Outside-woken run; the memory upkeep, from the
user's own words to Atlas), kept until a reading applies it or rejects it with why
(.scratch/atlas-memory/spec.md, The Rolodex;
docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md)."""

import sqlite3
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store.db import transaction
from atlas.store.lifecycles import ROLODEX_NOTES, RolodexNoteStatus

type NoteKind = Literal["person", "company", "group"]
# A run the user's own words started; the memory upkeep, from the user's own words; a run
# someone else's message started.
type LeftBy = Literal["users_run", "upkeep", "outside_run"]
type Outcome = Literal["applied", "rejected"]
KINDS: tuple[NoteKind, ...] = ("person", "company", "group")
OUTCOMES: tuple[Outcome, ...] = ("applied", "rejected")
_COLUMNS = (
    "id, about, kind, claim, words, source, left_by, session_id, task_id, left_at, status, why,"
    " settled_by, settled_at"
)


@dataclass(frozen=True)
class Note:
    """One note: whom it is about (a page's path or a name), the claim, the exact words it came
    from and where, who left it from which session and task, when, and how a reading settled it
    (`status` pending until then, with its reason, the reading's task and when)."""

    id: str
    about: str
    kind: NoteKind
    claim: str
    words: str
    source: str
    left_by: LeftBy
    session_id: str | None
    task_id: str | None
    left_at: float
    status: RolodexNoteStatus = "pending"
    why: str | None = None
    settled_by: str | None = None
    settled_at: float | None = None


class NotPending(Exception):
    """A note that doesn't exist, or that a reading settled already."""


def leave(
    database: sqlite3.Connection,
    *,
    about: str,
    kind: NoteKind,
    claim: str,
    words: str,
    source: str,
    left_by: LeftBy,
    now: float,
    session_id: str | None = None,
    task_id: str | None = None,
) -> Note:
    """Keep a note for the next reading."""
    note = Note(
        f"n_{uuid.uuid4().hex[:12]}",
        about,
        kind,
        claim,
        words,
        source,
        left_by,
        session_id,
        task_id,
        now,
    )
    with transaction(database):
        database.execute(
            "INSERT INTO rolodex_notes (id, about, kind, claim, words, source, left_by,"
            " session_id, task_id, left_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                note.id,
                about,
                kind,
                claim,
                words,
                source,
                left_by,
                session_id,
                task_id,
                now,
            ),
        )
    return note


def left_already(
    database: sqlite3.Connection,
    *,
    left_by: LeftBy,
    source: str,
    words: str,
    about: str,
    kind: NoteKind,
    claim: str,
) -> bool:
    """Whether this subject, kind and claim were already noted from these source words, pending
    or settled. Distinct claims sharing a quotation remain distinct notes."""
    row = database.execute(
        "SELECT 1 FROM rolodex_notes WHERE left_by = ? AND source = ? AND words = ?"
        " AND about = ? AND kind = ? AND claim = ? LIMIT 1",
        (left_by, source, words, about, kind, claim),
    ).fetchone()
    return row is not None


def pending(database: sqlite3.Connection, limit: int | None = None) -> list[Note]:
    """The notes no reading has settled yet, oldest first, at most `limit`."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM rolodex_notes WHERE status = 'pending'"
        " ORDER BY left_at, rowid LIMIT ?",
        (-1 if limit is None else limit,),
    )
    return [_note(row) for row in rows]


def settled(database: sqlite3.Connection) -> list[Note]:
    """The notes a reading applied or rejected, the most recently settled last."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM rolodex_notes WHERE status != 'pending' ORDER BY settled_at, rowid"
    )
    return [_note(row) for row in rows]


def settle(
    database: sqlite3.Connection,
    note_id: str,
    outcome: Outcome,
    *,
    why: str,
    reading: str | None,
    now: float,
) -> Note:
    """Record that a reading (its task, `reading`) applied or rejected a pending note, and why.
    Raises NotPending for a note that doesn't exist or is settled already."""
    with transaction(database):
        changed = ROLODEX_NOTES.move(
            database,
            note_id,
            outcome,
            sources=("pending",),
            sets={"why": why, "settled_by": reading, "settled_at": now},
        )
    if not changed:
        raise NotPending(note_id)
    row = database.execute(f"SELECT {_COLUMNS} FROM rolodex_notes WHERE id = ?", (note_id,))
    return _note(row.fetchone())


def forget_holding(database: sqlite3.Connection, forgotten: Callable[[str], bool]) -> None:
    """Forget every note, pending or settled, whose claim, words or the page it is about hold
    what the user forgot on What Atlas knows (`forgotten`)."""
    rows = database.execute("SELECT id, about, claim, words, why FROM rolodex_notes").fetchall()
    gone = [(row[0],) for row in rows if any(forgotten(str(text or "")) for text in row[1:])]
    with transaction(database):
        database.executemany("DELETE FROM rolodex_notes WHERE id = ?", gone)


def holding(database: sqlite3.Connection, forgotten: Callable[[str], bool]) -> bool:
    """Whether a note still holds what the user forgot."""
    rows = database.execute("SELECT about, claim, words, why FROM rolodex_notes").fetchall()
    return any(forgotten(str(text or "")) for row in rows for text in row)


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every note, pending or settled: the user's Forget everything."""
    with transaction(database):
        database.execute("DELETE FROM rolodex_notes")


def _note(row: tuple[object, ...]) -> Note:
    (
        note_id,
        about,
        kind,
        claim,
        words,
        source,
        left_by,
        session_id,
        task_id,
        left_at,
        status,
        why,
        settled_by,
        settled_at,
    ) = row
    return Note(
        str(note_id),
        str(about),
        cast(NoteKind, kind),
        str(claim),
        str(words),
        str(source),
        cast(LeftBy, left_by),
        cast("str | None", session_id),
        cast("str | None", task_id),
        float(cast(float, left_at)),
        cast(RolodexNoteStatus, status),
        cast("str | None", why),
        cast("str | None", settled_by),
        None if settled_at is None else float(cast(float, settled_at)),
    )
