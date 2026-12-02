"""Which meetings get a brief: the switch that leaves out meetings with nobody from outside the
user's company before a pre- or post-meeting brief starts. Whether a write-up updates the deal in
the user's CRM: on until the user switches it off
(docs/adr/2026-11-09-a-write-up-updates-the-deal-in-the-crm.md). And brief notes, retired 2026-11-04
(docs/adr/2026-11-04-a-lasting-change-is-the-users-own-skill.md): a lasting change to a brief is the
user's own version of its skill, the notes kept before move into it at engine start
(`api.brief_notes_moved`), and no run reads them. The table stays until no kept release writes it.
Forgetting a note or the switch answers with an undo that puts it back as it was."""

import json
import sqlite3
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, cast

from atlas.memory.threats import first_threat_message
from atlas.store.db import transaction
from atlas.store.rolodex_people import outside, rep_addresses

type Brief = Literal["morning", "pre", "post"]
type MeetingBrief = Literal["pre", "post"]
# Every meeting, or only those with someone from outside the user's company.
type BriefMeetings = Literal["all", "external"]

BRIEFS: tuple[Brief, ...] = ("morning", "pre", "post")
MEETING_BRIEFS: tuple[MeetingBrief, ...] = ("pre", "post")
# What a brief is called where the user reads its notes.
NAMES: dict[Brief, str] = {
    "morning": "morning brief",
    "pre": "pre-meeting brief",
    "post": "meeting write-up",
}
# The most a note held, while notes were kept.
MOST_NOTES = 20
MOST_CHARACTERS = 1000


@dataclass(frozen=True)
class Note:
    id: str
    brief: Brief
    text: str
    at: float
    # The chat the user asked in; None once corrected on What Atlas knows.
    session_id: str | None
    said: Literal["chat", "corrected"]


def notes(database: sqlite3.Connection, brief: Brief | None = None) -> list[Note]:
    """The notes on `brief` (every brief's when None), oldest first."""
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
    """Keep a new note on `brief`. Raises ValueError for words a note can't hold or a brief
    holding MOST_NOTES already."""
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
    """Put the note in new words, keeping its place; `session_id` None when the user corrected it
    on What Atlas knows. Raises ValueError for a note that isn't there."""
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
    """Forget the note; its undo. Raises ValueError for a note that isn't there."""
    note = find(database, note_id)
    if note is None:
        raise ValueError("That brief note isn't there any more.")
    with transaction(database):
        database.execute("DELETE FROM brief_notes WHERE id=?", (note_id,))
    return json.dumps({"brief_note": note.__dict__}, ensure_ascii=False)


def meetings(database: sqlite3.Connection, brief: MeetingBrief) -> BriefMeetings:
    row = database.execute("SELECT meetings FROM brief_meetings WHERE brief=?", (brief,)).fetchone()
    return cast(BriefMeetings, row[0]) if row else "all"


def set_meetings(
    database: sqlite3.Connection, brief: MeetingBrief, which: BriefMeetings, *, now: float
) -> str:
    """Set which meetings get `brief`; the undo that sets it back."""
    was = meetings(database, brief)
    with transaction(database):
        database.execute(
            "INSERT INTO brief_meetings(brief,meetings,at) VALUES(?,?,?) "
            "ON CONFLICT(brief) DO UPDATE SET meetings=excluded.meetings, at=excluded.at",
            (brief, which, now),
        )
    return json.dumps({"brief_meetings": {"brief": brief, "meetings": was}})


def updates_crm(database: sqlite3.Connection) -> bool:
    """Whether a meeting's write-up updates the deal in the user's CRM: on until switched off."""
    row = database.execute("SELECT updates FROM write_up_crm WHERE id=1").fetchone()
    return bool(row[0]) if row else True


def set_updates_crm(database: sqlite3.Connection, on: bool, *, now: float) -> None:
    """Turn a write-up's CRM update on or off."""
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
    """Put back what `undo` took: a forgotten note as it was, or the switch as it stood."""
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
    """Whether the user's switch leaves this meeting without `brief`: they asked for meetings with
    someone from outside their company only, and everyone else invited is from inside it. A
    meeting with nobody else invited isn't one of colleagues, so it keeps its brief."""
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
