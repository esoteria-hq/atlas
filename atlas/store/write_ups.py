"""A meeting's write-up in parts: its summary, decisions, risks (each raised in the meeting, with
its words, or Atlas's own reading), what the transcript didn't back, the promises made in it, the
moments worth finding in its transcript, kept with the write-up and its meeting; the user's verdict
on a write-up, the task Atlas runs for a promise the user asked it to do, and a rewrite's way back
to the write-up it replaced. No network and no model."""

import json
import sqlite3
from dataclasses import asdict, dataclass
from typing import Literal

from atlas.store import briefs
from atlas.store.db import transaction

type PromiseWhose = Literal["user", "theirs", "unclear"]
# Raised by someone in the meeting (its quote their words), or Atlas's own reading of it.
type RiskBasis = Literal["said", "inferred"]
type Verdict = Literal["up", "down"]


@dataclass(frozen=True)
class Promise:
    whose: PromiseWhose
    who: str
    task: str
    quote: str
    # A condition or hedge as said ("if legal signs off"); None for a firm promise.
    condition: str | None
    # A YYYY-MM-DD day, or the words it was said in.
    due: str | None
    doer: Literal["atlas", "you"] | None
    needs: str | None
    # The task Atlas runs for it once the user asked (Tell Atlas); where it stands is the API's
    # reading (`api/promise_states`).
    filed_task: str | None = None


@dataclass(frozen=True)
class Risk:
    text: str
    basis: RiskBasis
    # The transcript's words, for a risk someone said; None for Atlas's reading.
    quote: str | None


@dataclass(frozen=True)
class Unbacked:
    section: str
    line: str


@dataclass(frozen=True)
class WriteUpParts:
    write_up_id: str
    summary: str
    decisions: list[str]
    risks: list[Risk]
    # In the write-up's order; a promise's place is its index.
    promises: list[Promise]
    unbacked: list[Unbacked]
    verdict: Verdict | None = None
    # A rewrite whose earlier write-up can be put back.
    rewritten: bool = False
    # Questions that find a moment in the transcript, each backed by its words; None for a
    # write-up read before Atlas wrote them.
    moments: list[str] | None = None


@dataclass(frozen=True)
class Unread:
    """A finished meeting write-up not yet read into parts."""

    write_up_id: str
    meeting_id: str
    body: str
    transcript: list[dict[str, object]]


def unread(database: sqlite3.Connection, now: float, limit: int = 4) -> list[Unread]:
    """Finished meeting write-ups with no parts yet, oldest first: never read, or a failed
    reading whose time to try again (`keep_failed(retry_at=)`) has come by `now`. One written
    from the user's notes keeps no transcript to check its parts against, so it is never read."""
    rows = database.execute(
        "SELECT b.id, b.meeting_id, b.body, b.transcript_json FROM briefs b"
        " LEFT JOIN write_up_parts p ON p.write_up_id = b.id"
        " WHERE b.kind = 'post' AND b.stale = 0 AND b.body != '' AND b.meeting_id IS NOT NULL"
        " AND b.transcript_json IS NOT NULL"
        " AND (p.write_up_id IS NULL OR (p.state = 'failed' AND p.retry_at <= ?))"
        " ORDER BY b.created_at, b.rowid LIMIT ?",
        (now, limit),
    ).fetchall()
    return [Unread(row[0], row[1], row[2], json.loads(row[3] or "[]")) for row in rows]


def tries(database: sqlite3.Connection, write_up_id: str) -> int:
    """How many times a write-up's reading into parts has failed; 0 before any."""
    row = database.execute(
        "SELECT tries FROM write_up_parts WHERE write_up_id = ? AND state = 'failed'",
        (write_up_id,),
    ).fetchone()
    return int(row[0]) if row else 0


def keep(database: sqlite3.Connection, meeting_id: str, parts: WriteUpParts, *, now: float) -> None:
    """Keep a write-up's parts and its meeting's promises, all at once, in place of a failed
    reading of it."""
    with transaction(database):
        database.execute(
            "DELETE FROM write_up_parts WHERE write_up_id = ? AND state = 'failed'",
            (parts.write_up_id,),
        )
        database.execute(
            "INSERT INTO write_up_parts (write_up_id, state, summary, decisions, risks, unbacked,"
            " moments, created_at) VALUES (?, 'ready', ?, ?, ?, ?, ?, ?)",
            (
                parts.write_up_id,
                parts.summary,
                json.dumps(parts.decisions),
                json.dumps([asdict(r) for r in parts.risks]),
                json.dumps([[u.section, u.line] for u in parts.unbacked]),
                None if parts.moments is None else json.dumps(parts.moments),
                now,
            ),
        )
        database.executemany(
            "INSERT INTO meeting_promises (write_up_id, position, meeting_id, whose, who, task,"
            " quote, condition, due, doer, needs)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    parts.write_up_id,
                    position,
                    meeting_id,
                    p.whose,
                    p.who,
                    p.task,
                    p.quote,
                    p.condition,
                    p.due,
                    p.doer,
                    p.needs,
                )
                for position, p in enumerate(parts.promises)
            ],
        )


def keep_failed(
    database: sqlite3.Connection, write_up_id: str, *, now: float, retry_at: float | None = None
) -> None:
    """Remember that a write-up couldn't be read into parts, counting the try: it is read again
    at `retry_at`, never when that is None."""
    with transaction(database):
        database.execute(
            "INSERT INTO write_up_parts (write_up_id, state, created_at, tries, retry_at)"
            " VALUES (?, 'failed', ?, 1, ?) ON CONFLICT (write_up_id) DO UPDATE SET"
            " tries = tries + 1, retry_at = excluded.retry_at WHERE state = 'failed'",
            (write_up_id, now, retry_at),
        )


def of_meeting(database: sqlite3.Connection, meeting_id: str) -> WriteUpParts | None:
    """The parts of the meeting's newest finished write-up; None while it has none (not read
    yet, or its reading failed), so its page shows the write-up's words."""
    newest = newest_written(database, meeting_id)
    row = (
        database.execute(
            "SELECT write_up_id, state, summary, decisions, risks, unbacked, moments"
            " FROM write_up_parts"
            " WHERE write_up_id = ?",
            (newest[0],),
        ).fetchone()
        if newest
        else None
    )
    if newest is None or row is None or row[1] != "ready":
        return None
    promises = database.execute(
        "SELECT whose, who, task, quote, condition, due, doer, needs, position"
        " FROM meeting_promises WHERE write_up_id = ? ORDER BY position",
        (row[0],),
    ).fetchall()
    verdict = database.execute(
        "SELECT verdict FROM write_up_verdicts WHERE write_up_id = ?", (row[0],)
    ).fetchone()
    return WriteUpParts(
        write_up_id=row[0],
        summary=row[2],
        decisions=json.loads(row[3]),
        risks=[Risk(**risk) for risk in json.loads(row[4])],
        promises=[Promise(*p[:8], filed_task=filed_task(database, row[0], p[8])) for p in promises],
        unbacked=[Unbacked(section, line) for section, line in json.loads(row[5])],
        verdict=verdict[0] if verdict else None,
        rewritten=newest[1] is not None,
        moments=None if row[6] is None else json.loads(row[6]),
    )


def newest_written(database: sqlite3.Connection, meeting_id: str) -> tuple[str, str | None] | None:
    """The meeting's newest finished write-up and, when it is a rewrite whose earlier write-up is
    still there, that earlier one's id."""
    row = database.execute(
        "SELECT b.id, r.id FROM briefs b LEFT JOIN briefs r ON r.id = b.replaces AND r.stale = 0"
        " WHERE b.meeting_id = ? AND b.kind = 'post' AND b.stale = 0 AND b.body != ''"
        " ORDER BY b.created_at DESC, b.rowid DESC LIMIT 1",
        (meeting_id,),
    ).fetchone()
    return (row[0], row[1]) if row else None


def written_up(database: sqlite3.Connection) -> frozenset[str]:
    """The meetings with a finished write-up: those `of_meeting` may find parts for."""
    rows = database.execute(
        "SELECT DISTINCT meeting_id FROM briefs WHERE kind = 'post' AND stale = 0 AND body != ''"
        " AND meeting_id IS NOT NULL"
    ).fetchall()
    return frozenset(str(row[0]) for row in rows)


def promise(database: sqlite3.Connection, write_up_id: str, position: int) -> Promise | None:
    """One of a write-up's promises, by its place, with its task if Atlas was asked to do it."""
    row = database.execute(
        "SELECT whose, who, task, quote, condition, due, doer, needs"
        " FROM meeting_promises WHERE write_up_id = ? AND position = ?",
        (write_up_id, position),
    ).fetchone()
    return Promise(*row, filed_task=filed_task(database, write_up_id, position)) if row else None


def filed_task(database: sqlite3.Connection, write_up_id: str, position: int) -> str | None:
    """The task Atlas runs for the promise: its own, or, after a rewrite, the one filed for the
    same words in another write-up of the meeting; None when none was."""
    row = database.execute(
        "SELECT twin.task_id FROM meeting_promises p JOIN meeting_promises twin"
        " ON twin.meeting_id = p.meeting_id AND twin.quote = p.quote"
        " JOIN tasks t ON t.id = twin.task_id"
        " WHERE p.write_up_id = ? AND p.position = ?"
        " ORDER BY twin.write_up_id = p.write_up_id DESC, t.created_at DESC LIMIT 1",
        (write_up_id, position),
    ).fetchone()
    return row[0] if row else None


def file_promise(
    database: sqlite3.Connection, write_up_id: str, position: int, task_id: str
) -> None:
    """Remember the task Atlas runs for the promise."""
    with transaction(database):
        database.execute(
            "UPDATE meeting_promises SET task_id = ? WHERE write_up_id = ? AND position = ?",
            (task_id, write_up_id, position),
        )


def rate(
    database: sqlite3.Connection,
    write_up_id: str,
    verdict: Verdict | None,
    note: str | None,
    *,
    now: float,
) -> None:
    """Keep the rep's verdict on a write-up; None takes it back. A verdict without a note keeps
    the note it had when the verdict stays the same."""
    with transaction(database):
        if verdict is None:
            database.execute("DELETE FROM write_up_verdicts WHERE write_up_id = ?", (write_up_id,))
            return
        database.execute(
            "INSERT INTO write_up_verdicts (write_up_id, verdict, note, at) VALUES (?, ?, ?, ?)"
            " ON CONFLICT (write_up_id) DO UPDATE SET note = CASE"
            " WHEN excluded.note IS NOT NULL THEN excluded.note"
            " WHEN write_up_verdicts.verdict = excluded.verdict THEN write_up_verdicts.note"
            " END, verdict = excluded.verdict, at = excluded.at",
            (write_up_id, verdict, note, now),
        )


def recent_verdicts(database: sqlite3.Connection, limit: int = 5) -> list[tuple[Verdict, str]]:
    """The rep's newest verdicts on write-ups, each with its note ('' without one)."""
    rows = database.execute(
        "SELECT verdict, COALESCE(note, '') FROM write_up_verdicts ORDER BY at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    return [(row[0], row[1]) for row in rows]


def undo_rewrite(database: sqlite3.Connection, meeting_id: str) -> str:
    """Set the meeting's newest write-up aside when it is a rewrite (finished or still being
    written), so the one it replaced is the newest again; the rewrite's task id. Raises
    ValueError when the newest write-up replaced nothing still there."""
    row = database.execute(
        "SELECT b.id, b.task_id FROM briefs b JOIN briefs r ON r.id = b.replaces AND r.stale = 0"
        " WHERE b.id = (SELECT id FROM briefs WHERE meeting_id = ? AND kind = 'post'"
        " AND stale = 0 ORDER BY created_at DESC, rowid DESC LIMIT 1)",
        (meeting_id,),
    ).fetchone()
    if row is None:
        raise ValueError("There is no earlier write-up to put back.")
    with transaction(database):
        database.execute("UPDATE briefs SET stale = 1 WHERE id = ?", (row[0],))
        database.execute("UPDATE task_notifications SET delivered = 1 WHERE task_id = ?", (row[1],))
    return row[1]


def failed(database: sqlite3.Connection, meeting_id: str) -> bool:
    """Whether the meeting's newest write-up couldn't be written (`briefs.state`): no words, and
    its task failed, stuck or paused."""
    row = _newest(database, meeting_id)
    return bool(row) and briefs.state(*row) == "failed"


def writing(database: sqlite3.Connection, meeting_id: str) -> bool:
    """Whether Atlas is writing the meeting up now: its newest write-up is on its way
    (`briefs.on_its_way`; one waiting on the user isn't, so Run now writes it afresh)."""
    row = _newest(database, meeting_id)
    return bool(row) and briefs.on_its_way(*row)


def _newest(database: sqlite3.Connection, meeting_id: str) -> tuple[str, str, str | None] | None:
    """The meeting's newest write-up's words, and its task's status and wait."""
    return database.execute(
        "SELECT b.body, t.status, t.wait_reason FROM briefs b JOIN tasks t ON t.id = b.task_id"
        " WHERE b.meeting_id = ? AND b.kind = 'post' AND b.stale = 0"
        " ORDER BY b.created_at DESC, b.rowid DESC LIMIT 1",
        (meeting_id,),
    ).fetchone()
