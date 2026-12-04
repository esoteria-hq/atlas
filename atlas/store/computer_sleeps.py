"""Each time the computer Atlas runs on slept, as its kernel counted the sleep, and what Atlas set
going as it woke: the routines whose runs fell due, the Round slot current then and the source
readers woken to read on from their cursors (`api.wake_catch_up`). Where that catch-up stands is
read from the work itself each time (`catch_ups`, a few reads over every sleep kept): a routine's
run and its task, the Round's slot, a reader's acknowledged wake. Nothing here says the catch-up is
done; the work does."""

import sqlite3
import uuid
from dataclasses import dataclass
from typing import Literal

from atlas.store import connections, rounds, waits
from atlas.store.db import transaction

MAX_COUNTED_SLOTS = 1000

type Noticed = Literal["running", "starting"]

# Where one piece of the catch-up stands, read from its task or record:
# going (queued or at work), waiting (on the user, or on something that ends by itself), done,
# failed, stopped, deleted (the user deleted the run), skipped (the scheduler or the Round passed
# it by, and why), not_started (due, but nothing has taken it up yet).
type WorkState = Literal[
    "going",
    "waiting_on_you",
    "waiting",
    "done",
    "failed",
    "stopped",
    "deleted",
    "skipped",
    "not_started",
]
# Where a source reader stands: read on past its wake, still to read, failing (its problem),
# removed (no longer bound, so never read for this sleep) or its connection disconnected.
type ReadState = Literal["read", "reading", "failing", "removed", "disconnected"]

PENDING: frozenset[WorkState] = frozenset({"going", "waiting_on_you", "waiting", "not_started"})
NOT_DONE: frozenset[WorkState] = frozenset({"failed", "stopped", "deleted"})


@dataclass(frozen=True)
class Gauge:
    """The kernel's count of seconds asleep since boot, and when the boot began (Unix seconds)."""

    boot_at: float
    asleep: float


@dataclass(frozen=True)
class RoutineCatchUp:
    name: str
    # How many of its runs fell due while the computer slept; the scheduler takes one of them.
    slots: int
    state: WorkState
    reason: str | None = None


@dataclass(frozen=True)
class RoundCatchUp:
    slot_at: float
    state: WorkState
    reason: str | None = None


@dataclass(frozen=True)
class SourceCatchUp:
    connection_id: str
    provider: str
    address: str
    state: ReadState
    problem: str | None = None


@dataclass(frozen=True)
class CatchUp:
    """One sleep and where its catch-up stands now."""

    id: str
    slept_seconds: float
    woke_at: float
    noticed: Noticed
    routines: tuple[RoutineCatchUp, ...]
    round: RoundCatchUp | None
    # Round slots that passed while the computer slept, which never run late.
    rounds_missed: int
    sources: tuple[SourceCatchUp, ...]

    @property
    def pending(self) -> bool:
        """Whether any of it is still to happen."""
        return (
            any(each.state in PENDING for each in self.routines)
            or (self.round is not None and self.round.state in PENDING)
            or any(each.state == "reading" for each in self.sources)
        )

    @property
    def fell_short(self) -> bool:
        """Whether any of it ended without its result."""
        return (
            any(each.state in NOT_DONE for each in self.routines)
            or (self.round is not None and self.round.state in NOT_DONE)
            or any(each.state == "failing" for each in self.sources)
        )

    @property
    def passed_by(self) -> bool:
        """Whether any of it was skipped rather than done."""
        return any(each.state == "skipped" for each in self.routines) or (
            self.round is not None and self.round.state == "skipped"
        )


def gauge(database: sqlite3.Connection) -> Gauge | None:
    row = database.execute("SELECT boot_at, asleep FROM sleep_gauge WHERE id=1").fetchone()
    return Gauge(*row) if row else None


def keep_gauge(database: sqlite3.Connection, reading: Gauge) -> None:
    database.execute(
        "INSERT INTO sleep_gauge(id, boot_at, asleep) VALUES(1, ?, ?)"
        " ON CONFLICT(id) DO UPDATE SET boot_at=excluded.boot_at, asleep=excluded.asleep",
        (reading.boot_at, reading.asleep),
    )


def record(
    database: sqlite3.Connection,
    *,
    slept_seconds: float,
    woke_at: float,
    noticed: Noticed,
    round_slot_at: float | None,
    routines: list[tuple[str, float, int]],
    sources: list[tuple[str, str, int]],
    reading: Gauge,
) -> str:
    """Keep one sleep with what its catch-up set going, `routines` as (id, first slot, slots) and
    `sources` as (connection id, reader, wake generation), and the gauge as read, in one
    transaction: a restart after it reads the gauge as kept and finds no second sleep."""
    sleep_id = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO computer_sleeps(id, slept_seconds, woke_at, noticed, round_slot_at)"
            " VALUES(?,?,?,?,?)",
            (sleep_id, slept_seconds, woke_at, noticed, round_slot_at),
        )
        database.executemany(
            "INSERT INTO computer_sleep_routines(sleep_id, routine_id, first_slot, slots)"
            " VALUES(?,?,?,?)",
            [(sleep_id, *each) for each in routines],
        )
        database.executemany(
            "INSERT INTO computer_sleep_sources(sleep_id, connection_id, product, generation)"
            " VALUES(?,?,?,?)",
            [(sleep_id, *each) for each in sources],
        )
        keep_gauge(database, reading)
    return sleep_id


def asleep_at(database: sqlite3.Connection, moment: float) -> bool:
    """Whether the computer was asleep at `moment`, by a sleep Atlas saw from start to end."""
    found = database.execute(
        "SELECT 1 FROM computer_sleeps WHERE noticed='running'"
        " AND woke_at - slept_seconds <= ? AND ? < woke_at LIMIT 1",
        (moment, moment),
    ).fetchone()
    return found is not None


def counted(database: sqlite3.Connection, routine_id: str, slot: float) -> bool:
    """Whether a sleep counted the routine's run due at `slot` among those that fell due while
    the computer slept."""
    found = database.execute(
        "SELECT 1 FROM computer_sleep_routines WHERE routine_id=? AND first_slot=? LIMIT 1",
        (routine_id, slot),
    ).fetchone()
    return found is not None


def ids(database: sqlite3.Connection) -> list[str]:
    return [str(row[0]) for row in database.execute("SELECT id FROM computer_sleeps")]


def catch_up(database: sqlite3.Connection, sleep_id: str) -> CatchUp | None:
    """The sleep and where each piece of its catch-up stands now."""
    return next((each for each in catch_ups(database) if each.id == sleep_id), None)


def catch_ups(database: sqlite3.Connection) -> list[CatchUp]:
    """Every sleep and where each piece of its catch-up stands now, oldest first: a few reads over
    all of them, however many sleeps are kept."""
    sleeps = database.execute(
        "SELECT id, slept_seconds, woke_at, noticed, round_slot_at FROM computer_sleeps"
        " ORDER BY woke_at, id"
    ).fetchall()
    if not sleeps:
        return []
    missed = _rounds_missed(database)
    routines = _routines(database)
    slots = _rounds(database)
    sources = _sources(database, [str(row[0]) for row in sleeps])
    return [
        CatchUp(
            id=str(sleep_id),
            slept_seconds=float(slept_seconds),
            woke_at=float(woke_at),
            noticed=noticed,
            routines=tuple(routines.get(sleep_id, ())),
            round=None if round_slot_at is None else slots[float(round_slot_at)],
            rounds_missed=missed.get(sleep_id, 0),
            sources=sources.get(sleep_id, ()),
        )
        for sleep_id, slept_seconds, woke_at, noticed, round_slot_at in sleeps
    ]


def _rounds_missed(database: sqlite3.Connection) -> dict[str, int]:
    """Round slots missed because the computer slept, by sleep. A sleep found as Atlas started
    has none: when in Atlas's stop it slept isn't known, so its slots read as missed while Atlas
    wasn't running."""
    return {
        str(sleep_id): int(count)
        for sleep_id, count in database.execute(
            "SELECT s.id, count(*) FROM computer_sleeps s JOIN round_slots r"
            " ON r.state='missed' AND r.reason=? AND r.slot_at>=s.woke_at - s.slept_seconds"
            " AND r.slot_at<s.woke_at AND r.slot_at IS NOT s.round_slot_at"
            " WHERE s.noticed='running' GROUP BY s.id",
            (rounds.ASLEEP,),
        )
    }


def _routines(database: sqlite3.Connection) -> dict[str, list[RoutineCatchUp]]:
    """Each sleep's routines and the run the scheduler took for each: one it ran over one it
    passed by, the latest first."""
    rows = database.execute(
        "SELECT s.sleep_id, COALESCE(r.name, 'A routine'), s.slots,"
        " COALESCE(r.enabled AND NOT r.deleted, 0), rr.rowid IS NOT NULL, rr.skip_reason,"
        " rr.task_id IS NOT NULL, t.status, t.wait_reason,"
        # A run whose task is gone: Atlas's finished work expired (`finished_work`) left how it
        # ended, between its slot and the routine's next run taken; else the user deleted it.
        " (SELECT e.ended FROM expired_routine_runs e WHERE e.routine_id = rr.routine_id"
        "  AND e.task_id NOT IN (SELECT id FROM tasks) AND e.ended_at >= rr.scheduled_at"
        "  AND e.ended_at < COALESCE((SELECT min(n.scheduled_at) FROM routine_runs n"
        "   WHERE n.routine_id = rr.routine_id AND n.scheduled_at > rr.scheduled_at"
        "   AND n.skip_reason IS NULL), 1e18)"
        "  ORDER BY e.ended_at LIMIT 1)"
        " FROM computer_sleep_routines s JOIN computer_sleeps c ON c.id = s.sleep_id"
        " LEFT JOIN routines r ON r.id = s.routine_id"
        " LEFT JOIN routine_runs rr ON rr.rowid = (SELECT x.rowid FROM routine_runs x"
        "  WHERE x.routine_id = s.routine_id AND x.scheduled_at >= s.first_slot"
        "  AND x.scheduled_at <= c.woke_at"
        "  ORDER BY x.skip_reason IS NOT NULL, x.scheduled_at DESC LIMIT 1)"
        " LEFT JOIN tasks t ON t.id = rr.task_id"
        " ORDER BY s.first_slot, r.name"
    ).fetchall()
    found: dict[str, list[RoutineCatchUp]] = {}
    for sleep_id, name, slots, on, taken, skip, has_task, status, wait, expired in rows:
        state: WorkState
        reason: str | None = None
        if not taken:
            # A routine paused or deleted since never takes the run up.
            state, reason = ("not_started", None) if on else ("skipped", "the routine is off")
        elif skip is not None:
            state, reason = "skipped", str(skip)
        elif has_task:
            state = _state(status, wait)
        elif expired is not None:
            state = _state(str(expired), None)
        else:
            state = "deleted"
        found.setdefault(str(sleep_id), []).append(
            RoutineCatchUp(str(name), int(slots), state, reason)
        )
    return found


def _rounds(database: sqlite3.Connection) -> dict[float, RoundCatchUp]:
    """The Round slot current as each sleep ended, by its time."""
    ran = {
        float(slot_at): (has_task, status, wait)
        for slot_at, has_task, status, wait in database.execute(
            "SELECT r.slot_at, r.task_id IS NOT NULL, t.status, t.wait_reason FROM rounds r"
            " LEFT JOIN tasks t ON t.id = r.task_id"
            " WHERE r.slot_at IN (SELECT round_slot_at FROM computer_sleeps)"
        )
    }
    passed = {
        float(slot_at): (str(state), str(reason))
        for slot_at, state, reason in database.execute(
            "SELECT slot_at, state, reason FROM round_slots"
            " WHERE slot_at IN (SELECT round_slot_at FROM computer_sleeps)"
        )
    }
    latest = database.execute(
        "SELECT max(slot_at) FROM (SELECT slot_at FROM rounds UNION ALL SELECT slot_at"
        " FROM round_slots)"
    ).fetchone()[0]
    found: dict[float, RoundCatchUp] = {}
    for (slot,) in database.execute(
        "SELECT DISTINCT round_slot_at FROM computer_sleeps WHERE round_slot_at IS NOT NULL"
    ):
        slot_at = float(slot)
        later = latest is not None and float(latest) > slot_at
        if slot_at in ran:
            has_task, status, wait = ran[slot_at]
            # A Round's task gone is Atlas's own finished work expired.
            state = _state(status, wait) if has_task else "done"
            found[slot_at] = RoundCatchUp(slot_at, state)
        elif slot_at in passed:
            how, reason = passed[slot_at]
            # A slot skipped for now (the last Round still at work) may still run until it passes.
            for_good = how == "missed" or reason in _PASSED_FOR_GOOD or later
            found[slot_at] = RoundCatchUp(slot_at, "skipped" if for_good else "waiting", reason)
        elif later:
            found[slot_at] = RoundCatchUp(slot_at, "skipped", "its slot passed")
        else:
            found[slot_at] = RoundCatchUp(slot_at, "not_started")
    return found


# The reasons a Round slot is passed by for good (`api.rounds`): every other one is a wait that
# may still end in the slot's Round.
_PASSED_FOR_GOOD = ("proactivity is off", "nothing for the round to go over")


def _state(status: str | None, wait: str | None) -> WorkState:
    """A task's state as the catch-up tells it."""
    if status == "completed":
        return "done"
    if status == "failed":
        return "failed"
    if status == "stopped":
        return "stopped"
    if status == "waiting":
        return "waiting_on_you" if waits.need(wait) is not None else "waiting"
    return "going"


def _sources(
    database: sqlite3.Connection, sleep_ids: list[str]
) -> dict[str, tuple[SourceCatchUp, ...]]:
    """Each sleep's readers, `sleep_ids` oldest first. A reader is read once it acknowledged its
    wake and finished its pages with no problem left. One still to read that the newest sleep
    didn't wake was unbound since (a Slack channel unselected, Linear's ambient turned off): every
    reader bound then was woken, so nothing will read it for this sleep."""
    known = {each.id: each for each in connections.list_connections(database)}
    rows = database.execute(
        "SELECT s.sleep_id, s.connection_id, s.product, s.generation,"
        " COALESCE(w.acknowledged, 0), p.rowid IS NOT NULL, p.cursor, p.problem"
        " FROM computer_sleep_sources s"
        " LEFT JOIN source_wakes w ON w.connection_id = s.connection_id AND w.product = s.product"
        " LEFT JOIN source_positions p"
        "  ON p.connection_id = s.connection_id AND p.product = s.product"
        " ORDER BY s.connection_id, s.product"
    ).fetchall()
    newest = sleep_ids[-1]
    bound_now = {(str(row[1]), str(row[2])) for row in rows if row[0] == newest}
    found: dict[str, list[SourceCatchUp]] = {}
    for sleep_id, connection_id, product, generation, acknowledged, kept, cursor, problem in rows:
        account = known.get(str(connection_id))
        if account is None:
            reader = SourceCatchUp(str(connection_id), "", "", "disconnected")
        else:
            state: ReadState
            if problem is not None:
                state = "failing"
            elif acknowledged >= generation and (not kept or cursor is None):
                state = "read"
            elif account.problem is not None:
                state, problem = "failing", account.problem
            elif sleep_id != newest and (str(connection_id), str(product)) not in bound_now:
                state = "removed"
            else:
                state = "reading"
            reader = SourceCatchUp(account.id, account.provider, account.address, state, problem)
        found.setdefault(str(sleep_id), []).append(reader)
    return {sleep_id: tuple(each) for sleep_id, each in found.items()}
