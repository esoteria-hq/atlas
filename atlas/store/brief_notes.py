"""Which meetings get a brief: the switch that leaves out meetings with nobody from outside the
user's company. Notes retired: docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md."""

import json
import sqlite3
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.memory.threats import first_threat_message
from atlas.store.db import transaction
from atlas.store.rolodex_people import outside, rep_addresses

type Brief = Literal["morning", "pre", "post"]
type MeetingBrief = Literal["pre", "post"]
type BriefMeetings = Literal["all", "external"]

BRIEFS: tuple[Brief, ...] = ("morning", "pre", "post")
MEETING_BRIEFS: tuple[MeetingBrief, ...] = ("pre", "post")
NAMES: dict[Brief, str] = {
    "morning": "morning brief",
    "pre": "pre-meeting brief",
    "post": "meeting write-up",
}
MOST_NOTES = 20
MOST_CHARACTERS = 1000


@dataclass(frozen=True)
class Note:
    id: str
    brief: Brief
    text: str
    at: float
    session_id: str | None
    said: Literal["chat", "corrected"]


def notes(database: sqlite3.Connection, brief: Brief | None = None) -> list[Note]:
    """Every brief's when `brief` is None, oldest first."""
    rows = database.execute(
        "SELECT id,brief,text,at,session_id,said FROM brief_notes"
        + (" WHERE brief=?" if brief else "")
        + " ORDER BY at, id",
        (brief,) if brief else (),
    ).fetchall()
    return [Note(*row) for row in rows]


def find(database: sqlite3.Connection, note_id: str) -> Note | None:
    return next((n for n in notes(database) if n.id == note_id), None)


def add(
    database: sqlite3.Connection, brief: Brief, text: str, *, session_id: str | None, now: float
) -> Note:
    """Raises ValueError for words a note can't hold or a brief holding MOST_NOTES already."""
    words = _words(text)
    if len(notes(database, brief)) >= MOST_NOTES:
        raise ValueError(
            f"Your {NAMES[brief]} has {MOST_NOTES} notes already: change or remove one instead."
        )
    note = Note(uuid.uuid4().hex, brief, words, now, session_id, "chat")
    _insert(database, note)
    return note


def edit(
    database: sqlite3.Connection,
    note_id: str,
    text: str,
    *,
    session_id: str | None,
) -> Note:
    """Keeps the note's place. Raises ValueError for a note that isn't there."""
    words = _words(text)
    note = find(database, note_id)
    if note is None:
        raise ValueError("That brief note isn't there any more.")
    said = "chat" if session_id else "corrected"
    with transaction(database):
        database.execute(
            "UPDATE brief_notes SET text=?,session_id=?,said=? WHERE id=?",
            (words, session_id, said, note_id),
        )
    return Note(note.id, note.brief, words, note.at, session_id, said)


def forget(database: sqlite3.Connection, note_id: str) -> str:
    """Returns its undo. Raises ValueError for a note that isn't there."""
    note = find(database, note_id)
    if note is None:
        raise ValueError("That brief note isn't there any more.")
    with transaction(database):
        database.execute("DELETE FROM brief_notes WHERE id=?", (note_id,))
    return json.dumps({"brief_note": note.__dict__}, ensure_ascii=False)


def forget_holding(database: sqlite3.Connection, forgotten: Callable[[str], bool]) -> None:
    """Remove every brief note whose words match `forgotten`."""
    gone = [note.id for note in notes(database) if forgotten(note.text)]
    if not gone:
        return
    with transaction(database):
        database.executemany("DELETE FROM brief_notes WHERE id=?", [(note_id,) for note_id in gone])


def meetings(database: sqlite3.Connection, brief: MeetingBrief) -> BriefMeetings:
    row = database.execute("SELECT meetings FROM brief_meetings WHERE brief=?", (brief,)).fetchone()
    return cast(BriefMeetings, row[0]) if row else "all"


def set_meetings(
    database: sqlite3.Connection, brief: MeetingBrief, which: BriefMeetings, *, now: float
) -> str:
    """Returns the undo that sets it back."""
    was = meetings(database, brief)
    with transaction(database):
        database.execute(
            "INSERT INTO brief_meetings(brief,meetings,at) VALUES(?,?,?) "
            "ON CONFLICT(brief) DO UPDATE SET meetings=excluded.meetings, at=excluded.at",
            (brief, which, now),
        )
    return json.dumps({"brief_meetings": {"brief": brief, "meetings": was}})


def updates_crm_choice(database: sqlite3.Connection) -> bool | None:
    """The user's explicit CRM write-up setting, or None when unset."""
    row = database.execute("SELECT updates FROM write_up_crm WHERE id=1").fetchone()
    return bool(row[0]) if row else None


def updates_crm(database: sqlite3.Connection) -> bool:
    """On until switched off (docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md)."""
    chosen = updates_crm_choice(database)
    return True if chosen is None else chosen


def set_updates_crm(database: sqlite3.Connection, on: bool, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO write_up_crm(id,updates,at) VALUES(1,?,?) "
            "ON CONFLICT(id) DO UPDATE SET updates=excluded.updates, at=excluded.at",
            (int(on), now),
        )


def undoes(undo: str) -> bool:
    """Whether `undo` is one of this module's, rather than a memory file's."""
    try:
        parsed = json.loads(undo)
    except ValueError:
        return False
    return isinstance(parsed, dict) and bool(
        {"brief_note", "brief_meetings"} & set(cast(dict[str, object], parsed))
    )


def restore(database: sqlite3.Connection, undo: str, *, now: float) -> None:
    parsed = json.loads(undo)
    if "brief_meetings" in parsed:
        switch = parsed["brief_meetings"]
        if switch.get("brief") not in MEETING_BRIEFS or switch.get("meetings") not in (
            "all",
            "external",
        ):
            raise ValueError("That undo isn't one Atlas gave.")
        set_meetings(database, switch["brief"], switch["meetings"], now=now)
        return
    kept = parsed["brief_note"]
    note = Note(
        str(kept["id"]),
        kept["brief"],
        _words(str(kept["text"])),
        float(kept["at"]),
        kept.get("session_id"),
        "corrected" if kept.get("said") == "corrected" else "chat",
    )
    if note.brief not in BRIEFS:
        raise ValueError("That undo isn't one Atlas gave.")
    if find(database, note.id) is None:
        _insert(database, note)


def leaves_out(database: sqlite3.Connection, brief: MeetingBrief, attendees: Iterable[str]) -> bool:
    """A meeting with nobody else invited isn't one of colleagues, so it keeps its brief."""
    if meetings(database, brief) != "external":
        return False
    rep = rep_addresses(database)
    others = [a for a in attendees if a.strip().lower() not in rep]
    return bool(others) and not any(outside(a, rep) for a in others)


def _words(text: str) -> str:
    words = " ".join(text.split())
    if not words:
        raise ValueError("Say what the note should ask for.")
    if len(words) > MOST_CHARACTERS:
        raise ValueError(f"Keep a brief note under {MOST_CHARACTERS} characters.")
    if blocked := first_threat_message(words):
        raise ValueError(blocked)
    return words


def _insert(database: sqlite3.Connection, note: Note) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO brief_notes(id,brief,text,at,session_id,said) VALUES(?,?,?,?,?,?)",
            (note.id, note.brief, note.text, note.at, note.session_id, note.said),
        )
