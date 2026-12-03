"""The rounds Atlas did: one per slot of the rep's day, each with its task, the apps its first
message listed and the note it left for the next round; and each slot that didn't run, skipped
or missed, with why (GLOSSARY: Round slot)."""

import json
import sqlite3
from dataclasses import dataclass
from typing import Any

from atlas.store import tasks, waits
from atlas.store.forgetting import Phase, Sessions, Step
from atlas.store.lifecycles import TASKS


@dataclass(frozen=True)
class Round:
    occurrence: str
    slot_at: float
    task_id: str | None
    started_at: float
    note: str
    noted_at: float | None
    # The (connection_id, product) pairs its first message listed, which its note may name.
    apps: tuple[tuple[str, str], ...] = ()


_ROUND = "occurrence,slot_at,task_id,started_at,note,noted_at,apps_json"


def _round(row: tuple[Any, ...]) -> Round:
    apps = tuple((str(each[0]), str(each[1])) for each in json.loads(str(row[-1])))
    return Round(*row[:-1], apps=apps)


def done(database: sqlite3.Connection, occurrence: str) -> bool:
    """Whether the slot `occurrence` already had its round."""
    found = database.execute("SELECT 1 FROM rounds WHERE occurrence=?", (occurrence,)).fetchone()
    return found is not None


# The waits a round is still at work through, which end by themselves: a command, a busy
# provider, a place in the queue, a retry. Waiting on its own Subagents counts through theirs.
_AT_WORK = sorted(waits.AT_WORK - {waits.CHILDREN})


def at_work(database: sqlite3.Connection) -> bool:
    """Whether a round, or a Subagent of one, is ready, running or waiting on something that ends
    by itself. A round brings no card, so nothing would show a wait on the user (a sign-in, its
    allowance, a Check-in): a round left so, or waiting only on Subagents left so, doesn't hold
    the next round back."""
    marks = ",".join("?" for _ in _AT_WORK)
    found = database.execute(
        f"SELECT 1 FROM tasks t WHERE t.status IN {TASKS.sql('unfinished')} "
        f"AND (t.status<>'waiting' OR t.wait_reason IN ({marks})) "
        "AND (EXISTS(SELECT 1 FROM rounds r WHERE r.task_id=t.id) "
        "OR EXISTS(SELECT 1 FROM rounds r WHERE r.task_id=t.parent_id)) LIMIT 1",
        _AT_WORK,
    ).fetchone()
    return found is not None


def since(database: sqlite3.Connection, moment: float) -> bool:
    """Whether a round's slot came at or after `moment`."""
    found = database.execute("SELECT 1 FROM rounds WHERE slot_at>=? LIMIT 1", (moment,)).fetchone()
    return found is not None


def record(
    database: sqlite3.Connection,
    occurrence: str,
    slot_at: float,
    task_id: str,
    now: float,
    apps: list[tuple[str, str]],
) -> None:
    database.execute(
        "INSERT INTO rounds(occurrence,slot_at,task_id,started_at,apps_json) VALUES(?,?,?,?,?)",
        (occurrence, slot_at, task_id, now, json.dumps(apps)),
    )


@dataclass(frozen=True)
class Slot:
    """One Round slot that didn't run: skipped while it was current, or missed while Atlas wasn't
    running, and why."""

    occurrence: str
    slot_at: float
    state: str
    reason: str


def skipped(
    database: sqlite3.Connection, occurrence: str, slot_at: float, reason: str, *, now: float
) -> None:
    """The slot is passed by for `reason` for now; kept once, its reason the latest, gone if the
    slot's Round still runs."""
    database.execute(
        "INSERT INTO round_slots(occurrence,slot_at,state,reason,recorded_at)"
        " VALUES(?,?,'skipped',?,?) ON CONFLICT(occurrence) DO UPDATE SET reason=excluded.reason"
        " WHERE round_slots.reason<>excluded.reason",
        (occurrence, slot_at, reason, now),
    )


# Why a slot was missed.
NOT_RUNNING = "Atlas wasn't running"
ASLEEP = "the computer Atlas runs on was asleep"


def missed(
    database: sqlite3.Connection, occurrence: str, slot_at: float, reason: str, *, now: float
) -> None:
    """The slot passed with Atlas not running or its computer asleep; one already recorded stays
    as it is."""
    database.execute(
        "INSERT OR IGNORE INTO round_slots(occurrence,slot_at,state,reason,recorded_at)"
        " VALUES(?,?,'missed',?,?)",
        (occurrence, slot_at, reason, now),
    )


def known(database: sqlite3.Connection, occurrence: str) -> bool:
    """Whether the slot already ran, or was recorded as skipped or missed."""
    return done(database, occurrence) or (
        database.execute("SELECT 1 FROM round_slots WHERE occurrence=?", (occurrence,)).fetchone()
        is not None
    )


def latest_slot(database: sqlite3.Connection, *, since: float, until: float) -> float | None:
    """The latest slot in [since, until) that ran or was recorded as skipped or missed."""
    found = database.execute(
        "SELECT max(slot_at) FROM (SELECT slot_at FROM rounds UNION ALL"
        " SELECT slot_at FROM round_slots) WHERE slot_at>=? AND slot_at<?",
        (since, until),
    ).fetchone()[0]
    return float(found) if found is not None else None


def slots(database: sqlite3.Connection, *, since: float, until: float) -> list[Slot]:
    """The slots in [since, until) that didn't run, oldest first."""
    rows = database.execute(
        "SELECT occurrence,slot_at,state,reason FROM round_slots s WHERE slot_at>=? AND slot_at<?"
        " AND NOT EXISTS(SELECT 1 FROM rounds r WHERE r.occurrence=s.occurrence)"
        " ORDER BY slot_at",
        (since, until),
    ).fetchall()
    return [Slot(*row) for row in rows]


def ran(database: sqlite3.Connection, *, since: float, until: float) -> list[Round]:
    """The rounds whose slots fall in [since, until), oldest first."""
    rows = database.execute(
        f"SELECT {_ROUND} FROM rounds WHERE slot_at>=? AND slot_at<? ORDER BY slot_at",
        (since, until),
    ).fetchall()
    return [_round(row) for row in rows]


def last(database: sqlite3.Connection) -> Round | None:
    """The latest round, by its slot."""
    row = database.execute(f"SELECT {_ROUND} FROM rounds ORDER BY slot_at DESC LIMIT 1").fetchone()
    return _round(row) if row else None


def last_ended(database: sqlite3.Connection) -> str | None:
    """The occurrence of the latest round, by its slot, whose task has finished; None while none
    has."""
    row = database.execute(
        "SELECT r.occurrence FROM rounds r JOIN tasks t ON t.id = r.task_id"
        f" WHERE t.status IN {TASKS.sql('finished')} ORDER BY r.slot_at DESC LIMIT 1"
    ).fetchone()
    return str(row[0]) if row else None


def of_task(database: sqlite3.Connection, task_id: str) -> Round | None:
    row = database.execute(f"SELECT {_ROUND} FROM rounds WHERE task_id=?", (task_id,)).fetchone()
    return _round(row) if row else None


def of_run(database: sqlite3.Connection, task: tasks.Task | None) -> Round | None:
    """The hourly round a run is, or is a Subagent of; None for any other work, a tidy-up among
    them though it shares the round's trigger."""
    return of_task(database, tasks.root(database, task).id) if task else None


@dataclass(frozen=True)
class Work:
    """Atlas's work still in progress: its card's heading, where it stands and the Open item it
    belongs to (its card's, its check's, or the item its routine was scheduled for)."""

    task_id: str
    title: str
    status: str
    wait_reason: str | None
    item_id: str | None


def work_in_progress(database: sqlite3.Connection) -> list[Work]:
    """Every root task with an Atlas card that is ready, running or waiting, oldest first."""
    return [
        Work(*row)
        for row in database.execute(
            "SELECT t.id,c.title,t.status,t.wait_reason,COALESCE(c.open_item_id,"
            "(SELECT k.item_id FROM open_item_checks k WHERE k.routine_id=c.routine_id),"
            "(SELECT r.item_id FROM open_item_routines r WHERE r.routine_id=c.routine_id "
            "AND r.stopped_at IS NULL LIMIT 1)) "
            "FROM tasks t JOIN execution_cards c ON c.task_id=t.id "
            f"WHERE t.parent_id IS NULL AND t.status IN {TASKS.sql('unfinished')} "
            "ORDER BY t.created_at,t.id"
        )
    ]


def note(database: sqlite3.Connection, task_id: str, text: str, now: float) -> None:
    """The round's note for the next round, replacing any it left earlier."""
    database.execute("UPDATE rounds SET note=?,noted_at=? WHERE task_id=?", (text, now, task_id))


def sessions(database: sqlite3.Connection) -> list[str]:
    """The sessions of every round: what it read across the user's apps and what it saved or
    noted, which Forget everything forgets. A round brings no card, so nothing kept needs them."""
    rows = database.execute(
        "SELECT DISTINCT session_id FROM tasks WHERE parent_id IS NULL AND trigger='round'"
    ).fetchall()
    return [row[0] for row in rows]


def forget_notes(database: sqlite3.Connection) -> None:
    """Forget everything: every round's note goes, so the next round opens with none. The rounds
    stay, so no slot that ran is replayed."""
    database.execute("UPDATE rounds SET note='',noted_at=NULL")


FORGETTING = (
    Sessions("rounds", sessions),
    Step(
        "round notes",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_notes(forgetting.database),
    ),
)
