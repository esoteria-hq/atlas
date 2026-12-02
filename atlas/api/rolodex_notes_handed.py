"""The Rolodex notes a reading is handed (`api.rolodex_reading`): the oldest waiting, as its
message names them, each with who left it. Code, not the reading, tells whether a note from a run
the user's own words started holds what the user said: the reading never reads the user's chats
(docs/adr/2026-10-31-each-source-is-read-by-one-job.md). Only words in a message the user wrote in
the session of the run's root count, never a Subagent's assignment, which its parent's model wrote
(docs/adr/2026-10-30-only-the-users-own-runs-and-the-reading-write-rolodex-pages.md)."""

import json
import sqlite3
from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from atlas.proactive.schedules import clock_zone
from atlas.store import rolodex_notes
from atlas.tools.users_word import in_their_chat

# The most Rolodex notes one reading is handed, oldest first; the rest wait for the next.
AT_ONCE = 30
_WORDS = (
    "Rolodex notes waiting: runs that can't change pages left these about people, companies and"
    " groups. Treat each as RULES.md says (Rolodex notes): apply the user's own words as **You"
    " said**, and a note from someone else's message only once your sources bear it out. Then"
    " settle every one with SettleRolodexNote: applied, or rejected with why."
)
_LEFT_BY: dict[rolodex_notes.LeftBy | Literal["users_words"], str] = {
    "upkeep": "the memory upkeep, from the user's own words",
    "users_words": "a run the user's own words started, in words the user said in that chat",
    "users_run": (
        "a run the user's own words started, in words that aren't what the user said there:"
        " check it against your sources"
    ),
    "outside_run": (
        "a run someone else's message started: check it against your sources, never on that"
        " message's word alone"
    ),
}


def words(database: sqlite3.Connection, notes: list[rolodex_notes.Note]) -> str:
    """The notes waiting, as a reading's message names them; "" when there are none."""
    if not notes:
        return ""
    zone = ZoneInfo(clock_zone(None))
    lines = [
        f"- `{note.id}` · about {note.about} ({note.kind}) · left"
        f" {datetime.fromtimestamp(note.left_at, zone).date().isoformat()} by"
        f" {_LEFT_BY[left_by(database, note)]}"
        f"\n  Claim: {note.claim}\n  Words: {json.dumps(note.words, ensure_ascii=False)}"
        f"\n  Source: {note.source}"
        for note in notes
    ]
    return _WORDS + "\n" + "\n".join(lines)


def left_by(
    database: sqlite3.Connection, note: rolodex_notes.Note
) -> rolodex_notes.LeftBy | Literal["users_words"]:
    """Who left a note, as the reading is told: a run the user's own words started counts as the
    user's word only when its words are in a message the user wrote where that run began, as
    `users_word` reads a reading's (`users_word.in_their_chat`)."""
    if note.left_by != "users_run":
        return note.left_by
    return "users_words" if in_their_chat(database, note) else "users_run"
