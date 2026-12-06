"""The Rolodex's readings as rows: each run Atlas started to read the user's sources into the
pages, and its check."""

import json
import sqlite3
import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Literal, cast

from atlas.store import waits
from atlas.store.allowances import SPEND_CAP_REACHED
from atlas.store.db import transaction
from atlas.store.forgetting import Sessions
from atlas.store.lifecycles import TASKS

# `nightly` is the hourly reading: renaming a CHECK value in SQLite rebuilds the table.
type ReadingKind = Literal["first_fill", "nightly", "documents", "upload", "glances"]
LOGGED: dict[ReadingKind, str] = {
    "first_fill": "first fill",
    "nightly": "reading",
    "documents": "documents",
    "upload": "upload",
    "glances": "glances",
}
# Glances are read outside it (docs/adr/2026-11-05-both-hourly-jobs-read-glances.md).
DAILY: tuple[ReadingKind, ...] = ("nightly", "documents", "upload")
# The rest of the limit is kept for the reading's check
# (docs/adr/2026-11-25-a-rolodex-readings-changes-are-checked-before-they-land.md).
READING_SHARE = 0.75
READING_TOOLSET, CHECK_TOOLSET = "rolodex_reading", "rolodex_check"
_ENDED = TASKS.group("finished")
_ON_A_CARD = waits.of(meanings=("approval", "question"))
UPLOAD_TRIES = 3


def record(
    database: sqlite3.Connection,
    kind: ReadingKind,
    task_id: str,
    *,
    day: str,
    now: float,
    mac_on_line: bool,
    uploads: Sequence[tuple[str, int]] = (),
    owed: str | None = None,
    glances_to: int | None = None,
    folders: Collection[str] | None = None,
) -> str:
    """A reading begun; its id. `day` is the user's day (YYYY-MM-DD), `owed` a first fill's sources
    as JSON, `glances_to` the `seq` of the last Glance handed, `folders` None for none."""
    reading = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO rolodex_readings (id, kind, task_id, day, started_at, mac_on_line,"
            " uploads, owed, glances_to, folders) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                reading,
                kind,
                task_id,
                day,
                now,
                mac_on_line,
                json.dumps(list(uploads)),
                owed,
                glances_to,
                None if folders is None else json.dumps(sorted(folders)),
            ),
        )
    return reading


@dataclass(frozen=True)
class FoldersHanded:
    """`status` is the reading's task status, or how it ended once the task expired."""

    kind: ReadingKind
    folders: frozenset[str]
    started_at: float
    status: str | None


def folders_handed(database: sqlite3.Connection) -> list[FoldersHanded]:
    """Every reading handed Files folders to read whole, oldest first."""
    rows = database.execute(
        "SELECT r.kind, r.folders, r.started_at, coalesce(t.status, r.ended)"
        " FROM rolodex_readings r LEFT JOIN tasks t ON t.id = r.task_id"
        " WHERE r.folders IS NOT NULL ORDER BY r.started_at"
    )
    return [
        FoldersHanded(cast("ReadingKind", kind), frozenset(json.loads(folders)), began, status)
        for kind, folders, began, status in rows
    ]


def documents_last_read(database: sqlite3.Connection) -> float | None:
    """When the latest reading of the documents changed since the last began: a first fill's or a
    documents reading's, not one handed folders to read whole."""
    row = database.execute(
        "SELECT max(started_at) FROM rolodex_readings WHERE kind = 'first_fill'"
        " OR (kind = 'documents' AND folders IS NULL)"
    ).fetchone()
    return row[0]


def upload_given(
    database: sqlite3.Connection, upload_id: str, lines: int, *, now: float, wait: float
) -> bool:
    """Whether the file handed in `upload_id`, `lines` long now, isn't to be given to a reading now:
    one given all of it is at work, or ended less than `wait` seconds ago, or `UPLOAD_TRIES`
    readings were given it already. A part added since a reading began is given again."""
    rows = database.execute(
        "SELECT coalesce(t.status, r.ended), r.started_at, r.uploads FROM rolodex_readings r"
        " LEFT JOIN tasks t ON t.id = r.task_id WHERE r.kind = 'upload'"
        " AND (t.id IS NOT NULL OR r.ended IS NOT NULL)"
    ).fetchall()
    given = [
        (status, started)
        for status, started, uploads in rows
        for given_id, given_lines in json.loads(uploads)
        if given_id == upload_id and given_lines >= lines
    ]
    if any(status not in _ENDED for status, _ in given) or len(given) >= UPLOAD_TRIES:
        return True
    return any(now < started + wait for _, started in given)


def documents_owed(database: sqlite3.Connection) -> bool:
    """Whether a reading began with no Mac on the line after the last documents reading with the Mac
    on the line began (or with none ever): its documents wait for the Mac."""
    row = database.execute(
        "SELECT 1 FROM rolodex_readings WHERE mac_on_line = 0 AND kind != 'glances'"
        " AND started_at > coalesce((SELECT max(started_at) FROM rolodex_readings"
        " WHERE kind = 'documents' AND mac_on_line = 1), 0) LIMIT 1"
    ).fetchone()
    return row is not None


def at_work(database: sqlite3.Connection) -> bool:
    """Whether a reading's task has not ended yet and isn't waiting on a card the user decides
    (docs/adr/2026-11-16-a-reading-waiting-on-its-card-holds-up-no-other-reading.md)."""
    marks = ", ".join("?" for _ in _ON_A_CARD)
    row = database.execute(
        "SELECT 1 FROM rolodex_readings r JOIN tasks t ON t.id = r.task_id"
        f" WHERE t.status NOT IN {TASKS.sql('finished')}"
        f" AND NOT (t.status = 'waiting' AND coalesce(t.wait_reason, '') IN ({marks})) LIMIT 1",
        _ON_A_CARD,
    ).fetchone()
    return row is not None


def last_began(database: sqlite3.Connection, *kinds: ReadingKind) -> float | None:
    """When the latest reading of `kinds` began; None before any."""
    marks = ", ".join("?" for _ in kinds)
    row = database.execute(
        f"SELECT max(started_at) FROM rolodex_readings WHERE kind IN ({marks})", kinds
    ).fetchone()
    return row[0]


def recent_completed(database: sqlite3.Connection, kind: ReadingKind, limit: int) -> list[float]:
    """When the latest `limit` readings of `kind` that completed began, newest first; one whose
    task expired with Atlas's finished work by how it ended."""
    rows = database.execute(
        "SELECT r.started_at FROM rolodex_readings r LEFT JOIN tasks t ON t.id = r.task_id"
        " WHERE r.kind = ? AND coalesce(t.status, r.ended) = 'completed'"
        " ORDER BY r.started_at DESC LIMIT ?",
        (kind, limit),
    )
    return [float(began) for (began,) in rows]


def ended_as(database: sqlite3.Connection, reading: str) -> tuple[str | None, str | None]:
    """How the reading's task stands (its status, or how it ended once expired; None when
    nothing says) and its task's id (None once the task is gone)."""
    row = database.execute(
        "SELECT coalesce(t.status, r.ended), t.id FROM rolodex_readings r LEFT JOIN tasks t"
        " ON t.id = r.task_id WHERE r.id = ?",
        (reading,),
    ).fetchone()
    return (row[0], row[1]) if row else (None, None)


def last_ended(database: sqlite3.Connection, kind: ReadingKind) -> tuple[float, str | None] | None:
    """When the latest reading of `kind` began and its task's status (None once the task is
    gone); None before any."""
    row = database.execute(
        "SELECT r.started_at, t.status FROM rolodex_readings r LEFT JOIN tasks t"
        " ON t.id = r.task_id WHERE r.kind = ? ORDER BY r.started_at DESC LIMIT 1",
        (kind,),
    ).fetchone()
    return (float(row[0]), row[1]) if row else None


def settle_glances_read_to(database: sqlite3.Connection) -> int:
    """Move the readings' mark over Glances up to the last Glance handed to a reading that
    completed, and return it (0 before any). A reading that failed or stopped moves it nowhere, so
    its Glances are handed again."""
    (kept,) = database.execute(
        "SELECT coalesce(max(read_to), 0) FROM rolodex_glances_read"
    ).fetchone()
    (done,) = database.execute(
        "SELECT coalesce(max(r.glances_to), 0) FROM rolodex_readings r"
        " JOIN tasks t ON t.id = r.task_id WHERE r.kind = 'glances' AND t.status = 'completed'"
    ).fetchone()
    if done > kept:
        with transaction(database):
            database.execute(
                "INSERT INTO rolodex_glances_read (one, read_to) VALUES (1, ?)"
                " ON CONFLICT (one) DO UPDATE SET read_to = max(read_to, excluded.read_to)",
                (done,),
            )
    return int(max(kept, done))


def began(database: sqlite3.Connection, kind: ReadingKind) -> bool:
    row = database.execute("SELECT 1 FROM rolodex_readings WHERE kind = ? LIMIT 1", (kind,))
    return row.fetchone() is not None


def spent(database: sqlite3.Connection, *kinds: ReadingKind, day: str | None = None) -> float:
    """What the readings of `kinds` and their checks have cost, in US dollars; with `day`, only that
    day's readings'."""
    marks = ", ".join("?" for _ in kinds)
    (cost,) = database.execute(
        "SELECT coalesce(sum(coalesce(t.spent_usd, r.spent_usd, 0)"
        " + coalesce(c.spent_usd, r.check_spent_usd, 0)), 0) FROM rolodex_readings r"
        " LEFT JOIN tasks t ON t.id = r.task_id LEFT JOIN tasks c ON c.id = r.check_task_id"
        f" WHERE r.kind IN ({marks}) AND (? IS NULL OR r.day = ?)",
        (*kinds, day, day),
    ).fetchone()
    return float(cost)


def left_of(limit: float | None, spent: float) -> float | None:
    """What is left of a reading's `limit` once `spent`: None while it has no limit."""
    return None if limit is None else limit - spent


def reading_cap(left: float) -> float:
    return left * READING_SHARE


def pays(
    database: sqlite3.Connection,
    left: float | None,
    least: float,
    *kinds: ReadingKind,
    day: str | None = None,
) -> bool:
    """Whether `left` dollars of a limit can pay for a reading of `kinds`: its `reading_cap` more
    than `least` and more than the cap the latest such reading found too little. Always, with no
    limit (`left` None)."""
    if left is None:
        return True
    marks = ", ".join("?" for _ in kinds)
    row = database.execute(
        "SELECT t.spend_cap_usd, t.status = 'failed' AND instr(t.result, ?) > 0"
        " AND NOT EXISTS (SELECT 1 FROM call_allowances a WHERE a.task_id = t.id)"
        f" FROM rolodex_readings r JOIN tasks t ON t.id = r.task_id WHERE r.kind IN ({marks})"
        " AND (? IS NULL OR r.day = ?) ORDER BY r.started_at DESC LIMIT 1",
        (SPEND_CAP_REACHED, *kinds, day, day),
    ).fetchone()
    too_little = row[0] if row is not None and row[1] and row[0] is not None else None
    cap = reading_cap(left)
    return cap > least and (too_little is None or cap > too_little)


def stopped_unnoted(
    database: sqlite3.Connection, held: Collection[str] = ()
) -> list[tuple[str, ReadingKind, str]]:
    """Readings that ended failed and log.md doesn't say so yet, but those whose task is in `held`:
    each one's id, kind and why its run ended, oldest first."""
    rows = database.execute(
        "SELECT r.id, r.kind, t.result, t.id FROM rolodex_readings r"
        " JOIN tasks t ON t.id = r.task_id"
        " WHERE t.status = 'failed' AND r.noted = 0 ORDER BY r.started_at"
    )
    return [
        (str(i), cast("ReadingKind", k), str(why or ""))
        for i, k, why, task in rows
        if task not in held
    ]


def noted(database: sqlite3.Connection, reading: str) -> None:
    with transaction(database):
        database.execute("UPDATE rolodex_readings SET noted = 1 WHERE id = ?", (reading,))


def fills_seen(database: sqlite3.Connection) -> dict[str, tuple[float, int]]:
    """Each source whose first fill code saw done: when its connection was made then, and how many
    `done` headings log.md had for it."""
    rows = database.execute("SELECT source, connected_at, dones FROM rolodex_source_fills")
    return {source: (connected_at, dones) for source, connected_at, dones in rows}


def saw_fill(database: sqlite3.Connection, source: str, connected_at: float, dones: int) -> None:
    with transaction(database):
        database.execute(
            "INSERT INTO rolodex_source_fills (source, connected_at, dones) VALUES (?, ?, ?)"
            " ON CONFLICT (source) DO UPDATE SET connected_at = excluded.connected_at,"
            " dones = excluded.dones",
            (source, connected_at, dones),
        )


def sessions(database: sqlite3.Connection) -> list[str]:
    rows = database.execute(
        "SELECT DISTINCT t.session_id FROM rolodex_readings r JOIN tasks t"
        " ON t.id = r.task_id OR t.id = r.check_task_id"
    )
    return [str(session_id) for (session_id,) in rows]


@dataclass(frozen=True)
class Held:
    id: str
    kind: ReadingKind
    day: str
    started_at: float
    status: str | None
    check: str | None
    check_status: str | None

    @property
    def ended(self) -> bool:
        return self.status is None or self.status in _ENDED

    @property
    def checked(self) -> bool:
        return self.check is not None and (self.check_status is None or self.check_status in _ENDED)


def held(database: sqlite3.Connection, tasks: Collection[str]) -> dict[str, Held]:
    marks = ", ".join("?" for _ in tasks)
    rows = database.execute(
        "SELECT r.task_id, r.id, r.kind, r.day, r.started_at, coalesce(t.status, r.ended),"
        " r.check_task_id, c.status FROM rolodex_readings r LEFT JOIN tasks t ON t.id = r.task_id"
        f" LEFT JOIN tasks c ON c.id = r.check_task_id WHERE r.task_id IN ({marks})",
        tuple(tasks),
    )
    return {
        task: Held(i, cast("ReadingKind", kind), day, float(began), status, check, check_status)
        for task, i, kind, day, began, status, check, check_status in rows
    }


def record_check(database: sqlite3.Connection, reading: str, check_task: str) -> None:
    with transaction(database):
        database.execute(
            "UPDATE rolodex_readings SET check_task_id = ? WHERE id = ?", (check_task, reading)
        )


def held_by(database: sqlite3.Connection, task_id: str, toolset: str | None) -> str | None:
    """The reading (its task) whose held copy a run works in: a reading's own task, or the
    reading a check checks; None for any other run."""
    if toolset == READING_TOOLSET:
        return task_id
    if toolset != CHECK_TOOLSET:
        return None
    row = database.execute(
        "SELECT task_id FROM rolodex_readings WHERE check_task_id = ?", (task_id,)
    ).fetchone()
    return row[0] if row else None


def forget_all(database: sqlite3.Connection) -> None:
    """Forget every reading and which sources' first fills were seen done, so the next is a first
    fill again; run after the readings' sessions went."""
    with transaction(database):
        database.execute("DELETE FROM rolodex_readings")
        database.execute("DELETE FROM rolodex_source_fills")


FORGETTING = (Sessions("Rolodex readings", sessions),)
