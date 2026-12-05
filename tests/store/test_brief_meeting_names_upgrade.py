"""A brief written before Atlas kept its meeting's name apart (`briefs.meeting_title`) has the name
its title gave, and its heading on Documents stays the meeting's name."""

import sqlite3
from contextlib import closing

from atlas.api import written_documents
from atlas.store import db, sessions, tasks

MIGRATION = db.MIGRATIONS / "202612051203_briefs_tag_their_meetings_name.sql"
NOW = 1_800_000_000.0
TITLES = {
    "pre-acme": ("pre", "Pre-meeting brief: Acme: renewal"),
    "post-hiring": ("post", "Post-meeting brief: Hiring"),
    "post-unnamed": ("post", "Post-meeting brief: "),
    "pre-failed": ("pre", "Pre-meeting brief"),
    "morning": ("morning", "Three renewals due by 12:00"),
}


def _brief(database: sqlite3.Connection, brief_id: str, kind: str, title: str) -> None:
    sessions.create_session(database, brief_id, source="event", model="", now=NOW)
    said = sessions.add_message(database, brief_id, sessions.Message("user", title), now=NOW)
    task = tasks.begin(
        database,
        session_id=brief_id,
        message_id=said,
        instruction=title,
        trigger="event",
        toolset="brief",
        owner="test",
        now=NOW,
    )
    database.execute(
        "INSERT INTO briefs(id,kind,occurrence,for_date,title,created_at,task_id,skill_id,"
        "skill_version,body) VALUES(?,?,?,?,?,?,?,'brief','1','# Brief\n\nWhat to ask.')",
        (brief_id, kind, brief_id, "2027-01-15", title, NOW, task.id),
    )


def _after_tagging(times: int) -> dict[str, tuple[str | None, str]]:
    ids = {name: f"{name}-{times}" for name in TITLES}
    with closing(db.connect()) as database:
        for name, (kind, title) in TITLES.items():
            _brief(database, ids[name], kind, title)
        database.commit()
        for _ in range(times):
            database.executescript(MIGRATION.read_text())
        named = dict(database.execute("SELECT id, meeting_title FROM briefs").fetchall())
        shown = {
            name: found.title
            for name, brief_id in ids.items()
            if (found := written_documents.find(database, brief_id, None))
        }
        return {name: (named[ids[name]], shown[name]) for name in TITLES}


def test_a_brief_keeps_the_meeting_name_its_title_gave_and_its_heading() -> None:
    assert _after_tagging(1) == {
        "pre-acme": ("Acme: renewal", "Acme: renewal"),
        "post-hiring": ("Hiring", "Hiring"),
        "post-unnamed": ("", "Post-meeting brief: "),
        "pre-failed": (None, "Pre-meeting brief"),
        "morning": (None, "Three renewals due by 12:00"),
    }


def test_tagging_twice_ends_as_tagging_once() -> None:
    assert _after_tagging(2) == _after_tagging(1)
