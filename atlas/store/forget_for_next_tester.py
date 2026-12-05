"""What `atlas forget-everything --next-tester` takes beyond Forget everything, on a test profile
`profilectl reset` readies for its next tester.

What a test profile keeps for its next tester, the one list the glossary, the server's README and
the Forget everything guide point to: the account, its connected apps and their data, settings
and rules (the brief switches among them), the user's routines (a stuck one waiting on its fix
among them), meetings and their recordings (the calendar's), campaigns and lists, who is Left
out, the Atlas balance's money, how far first discovery got, and the receipts that keep a
connector write from being made twice."""

import sqlite3

from atlas.store import published_files
from atlas.store.db import transaction
from atlas.store.forgetting import Declaration, Phase, Sessions, Step


def every_session(database: sqlite3.Connection) -> list[str]:
    rows = database.execute("SELECT id FROM sessions ORDER BY started_at, rowid").fetchall()
    return [session_id for (session_id,) in rows]


def forget_what_is_left(database: sqlite3.Connection) -> None:
    with transaction(database):
        database.execute("DELETE FROM routine_runs WHERE task_id IS NULL")
        database.execute("DELETE FROM expired_routine_runs")
        database.execute("DELETE FROM brief_slots")
    for (file_id,) in database.execute("SELECT id FROM published_files").fetchall():
        published_files.delete(database, file_id)
    with transaction(database):
        database.execute(
            "DELETE FROM docs WHERE NOT EXISTS (SELECT 1 FROM doc_versions v "
            "JOIN published_files f ON f.id=v.file_id WHERE v.doc_id=docs.id)"
        )
        database.execute(
            "DELETE FROM canvases WHERE NOT EXISTS "
            "(SELECT 1 FROM canvas_versions v WHERE v.canvas_id=canvases.id)"
        )
        database.execute(
            "DELETE FROM document_reads WHERE file_id NOT IN (SELECT id FROM published_files)"
        )
        database.execute("DELETE FROM saved_drafts")
        database.execute("DELETE FROM calendar_creates WHERE event_id IS NOT NULL")


FORGETTING: tuple[Declaration, ...] = (
    Sessions("every session left: Atlas's own past work, briefs and page asks", every_session),
    Step(
        "the last tester's runs, files, drafts and invites",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_what_is_left(forgetting.database),
    ),
)
