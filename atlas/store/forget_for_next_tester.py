"""What `atlas forget-everything --next-tester` takes beyond Forget everything, on a test profile
`profilectl reset` readies for its next tester, so Home, Needs you, What Atlas did and Documents
show nothing of the last tester's world: Atlas's own past work and every brief and file it made,
which Forget everything keeps because a real user keeps them (`forget_everything_tables`:
`_ROUTINES`, `_MEETINGS`, `_FILES`, `_WHAT_ATLAS_DID`). Forget everything runs these declarations
(`FORGETTING`) after its own, phase by phase:

- every session left (`every_session`): a background run's (a job's, an event's, a routine's run,
  Atlas's own check), a brief's and a page ask's, each as the user's Delete takes it, so its
  cards, Findings and results go with its tasks and a brief with its task. The steps after the
  sessions then find what each left (a card's dismissal, a demonstration's words);
- then what that leaves pointing at nothing, or that would still show the old world
  (`forget_what_is_left`):
  - each routine run whose task went (`routine_runs`, its task set NULL by the cascade) and each
    run kept after its task expired (`expired_routine_runs`): the routines' history. A routine
    stays and runs on at its own next time (`routines.next_at`); brief delivery admits a gone
    brief's occurrence again, which a run left behind would make fail on
    `UNIQUE(routine_id, occurrence)`;
  - the morning slots Atlas waited for (`brief_slots`): one whose window passed with its brief
    gone would be admitted as a missed, stuck brief saying Atlas wasn't running then. With none, a
    morning still inside its window is written afresh and one past it waits for tomorrow;
  - every file Atlas published, through `published_files.delete` (its row, bytes, PDF copy and
    previews; what hangs from it by a cascade: sends, shares, sources, summaries, checks, Drive
    placements, Canvas versions);
  - what names a file without a foreign key: each Doc and Canvas left with no file, which is every
    one, the user's own Docs too, since every file goes; and each document's read stamp;
  - the email drafts Atlas saved and the invites it sent (`saved_drafts`, `calendar_creates`),
    which What Atlas did lists; the drafts stay in the user's mail and the events on their
    calendar, and a reply drafted again on such a thread is a new draft beside the old one.

What a test profile keeps for its next tester, the one list the glossary, the server's README and
the Forget everything guide point to: the account, its connected apps and their data, settings
and rules (the brief switches among them), the user's routines (a stuck one waiting on its fix
among them), meetings and their recordings (the calendar's), campaigns and lists, who is Left
out, the Atlas balance's money, how far first discovery got, and the receipts that keep a
connector write from being made twice. Running it again ends the same."""

import sqlite3

from atlas.store import published_files
from atlas.store.db import transaction
from atlas.store.forgetting import Declaration, Phase, Sessions, Step


def every_session(database: sqlite3.Connection) -> list[str]:
    """Every session, oldest first."""
    rows = database.execute("SELECT id FROM sessions ORDER BY started_at, rowid").fetchall()
    return [session_id for (session_id,) in rows]


def forget_what_is_left(database: sqlite3.Connection) -> None:
    """Once every session went: the routine runs left without a task and those kept after theirs
    expired, the morning slots, every published file and the Docs, Canvases and read stamps they
    leave, and the drafts saved and invites sent."""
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
