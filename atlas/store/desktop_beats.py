"""The desktop's timings, kept beside the Traces: each belongs to the run of its session that
covers it, from the end of the session's run before to the start of its run after. Details are
scrubbed of credentials before they are stored. A beat goes with its session; one with none (an
error logged with no chat open, or one naming a session already gone) after 90 days
(`drop_sessionless_before`)."""

import sqlite3
from dataclasses import dataclass

from atlas.store import runs, sessions, trace_texts
from atlas.store.db import transaction


@dataclass(frozen=True)
class Beat:
    kind: str
    at: float
    session_id: str | None
    detail: str


def keep(database: sqlite3.Connection, beats: list[Beat]) -> None:
    """Store `beats`. One naming a session the store doesn't hold (deleted while its window still
    showed it, or before beats held through an outage arrived) is kept with none, so it can't
    outlive the 90 days for want of a session to go with."""
    named = sorted({beat.session_id for beat in beats if beat.session_id is not None})
    with transaction(database):
        held = sessions.sources(database, named)
        database.executemany(
            "INSERT INTO desktop_beats (kind, at, session_id, detail) VALUES (?, ?, ?, ?)",
            [
                (
                    beat.kind,
                    beat.at,
                    beat.session_id if beat.session_id in held else None,
                    trace_texts.scrubbed(beat.detail),
                )
                for beat in beats
            ],
        )


def of_run(database: sqlite3.Connection, run: runs.Run) -> list[Beat]:
    """The run's beats, oldest first: its session's from the run before's end to the run after's
    start (a press is timed before its run starts, its typing after it ends)."""
    before = database.execute(
        "SELECT max(ended_at) FROM runs WHERE session_id = ? AND started_at < ?",
        (run.session_id, run.started_at),
    ).fetchone()[0]
    after = database.execute(
        "SELECT min(started_at) FROM runs WHERE session_id = ? AND started_at > ?",
        (run.session_id, run.started_at),
    ).fetchone()[0]
    rows = database.execute(
        "SELECT kind, at, session_id, detail FROM desktop_beats WHERE session_id = ?"
        " AND at >= ? AND at < ? ORDER BY at, id",
        (run.session_id, before or 0, after or float("inf")),
    ).fetchall()
    return [Beat(*row) for row in rows]


def drop_sessionless_before(database: sqlite3.Connection, before: float) -> None:
    """Delete the beats with no session (an error logged with no chat open) from before `before`
    (Unix seconds): having no session to go with, they last 90 days, as job runs' calls do."""
    with transaction(database):
        database.execute("DELETE FROM desktop_beats WHERE session_id IS NULL AND at < ?", (before,))


def since(database: sqlite3.Connection, at: float) -> list[Beat]:
    """Every beat from `at` on, oldest first, for a timeline."""
    rows = database.execute(
        "SELECT kind, at, session_id, detail FROM desktop_beats WHERE at >= ? ORDER BY at, id",
        (at,),
    ).fetchall()
    return [Beat(*row) for row in rows]
