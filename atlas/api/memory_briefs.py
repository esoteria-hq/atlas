"""The user's briefs on What Atlas knows: each Brief note (`brief_note:<id>`, its brief named
before its words, Edit starting from the words alone) and each meetings switch that is on
(`brief_meetings:<pre|post>`), which memory.edit, memory.forget and memory.restore change through
`store.brief_notes` like any other memory. A switch has nothing to edit: Forget turns it off."""

import sqlite3

from atlas.api.contracts.memory import MemoryPoint, MemorySource
from atlas.memory.addressing import as_you, in_its_voice
from atlas.store import brief_notes
from atlas.store.brief_notes import MEETING_BRIEFS, Brief, MeetingBrief
from atlas.store.sessions import find_session

_NOTE = "brief_note:"
_SWITCH = "brief_meetings:"
# A note's brief as the line names it, before the note's words.
_TITLES: dict[Brief, str] = {
    "morning": "Morning brief",
    "pre": "Pre-meeting brief",
    "post": "Meeting write-up",
}
_SWITCHES: dict[MeetingBrief, str] = {
    "pre": "Pre-meeting briefs: only meetings with someone outside your company",
    "post": "Meeting write-ups: only meetings with someone outside your company",
}


def owns(point: str) -> bool:
    return point.startswith((_NOTE, _SWITCH))


def points(database: sqlite3.Connection) -> list[MemoryPoint]:
    """The user's brief notes, oldest first, then the switches that are on."""
    listed = [
        MemoryPoint(
            id=_NOTE + note.id,
            text=f"{_TITLES[note.brief]}: {note.text}",
            shown=f"{_TITLES[note.brief]}: {as_you(note.text)}",
            group="briefs",
            kind="brief_note",
            source=_source(database, note),
            at=note.at,
            raw=as_you(note.text),
        )
        for note in brief_notes.notes(database)
    ]
    return listed + [
        MemoryPoint(
            id=_SWITCH + brief,
            text=_SWITCHES[brief],
            shown=_SWITCHES[brief],
            group="briefs",
            kind="brief_meetings",
            source=None,
            at=None,
            raw=None,
        )
        for brief in MEETING_BRIEFS
        if brief_notes.meetings(database, brief) == "external"
    ]


def edit(database: sqlite3.Connection, point: str, text: str) -> None:
    """Put a note in the user's words, read in the voice the note was shown in
    (`addressing.in_its_voice`). Raises ValueError for a switch or a note that's gone."""
    if not point.startswith(_NOTE):
        raise ValueError("A switch has no words to edit: Forget turns it off.")
    note = brief_notes.find(database, point.removeprefix(_NOTE))
    if note is None:
        raise ValueError("That brief note isn't there any more.")
    brief_notes.edit(database, note.id, in_its_voice(note.text, text), session_id=None)


def forget(database: sqlite3.Connection, point: str, now: float) -> str:
    """Forget a note, or turn a switch off (every meeting gets its brief again); its undo."""
    if point.startswith(_NOTE):
        return brief_notes.forget(database, point.removeprefix(_NOTE))
    brief = point.removeprefix(_SWITCH)
    if brief not in MEETING_BRIEFS:
        raise ValueError("There is no such brief switch.")
    return brief_notes.set_meetings(database, brief, "all", now=now)


def _source(database: sqlite3.Connection, note: brief_notes.Note) -> MemorySource:
    if note.said == "corrected" or note.session_id is None:
        return MemorySource(kind="corrected")
    session = find_session(database, note.session_id)
    return MemorySource(kind="chat", title=session.title if session and session.title else None)
