"""Persisted routine definitions, who made each one, and links to durable task executions."""

import json
import sqlite3
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from atlas.store import routine_memory, routine_states, sessions, task_folders, tasks
from atlas.store.db import transaction
from atlas.store.forgetting import Phase, Step
from atlas.store.lifecycles import TASKS


@dataclass(frozen=True)
class Routine:
    id: str
    name: str
    instruction: str
    schedule: str | None
    timezone: str
    enabled: bool
    next_at: float | None
    deleted: bool
    created_at: float
    max_delay_seconds: int
    revision: int
    # The trigger as saved (`RoutineTrigger`): {} for a built-in brief.
    trigger_json: str
    ends_at: float | None
    follows_rep: bool
    timing: str | None = None
    early_minutes: int | None = None
    late_minutes: int | None = None
    # What it does in plain words, as the app shows it; None until one is written.
    description: str | None = None
    muted: bool = False
    stop_reason: str | None = None
    stop_note: str | None = None
    teammate_id: str | None = None

    @property
    def saved_timing(self) -> "Timing":
        """When its runs may start around their time; exact for a routine saved before timing."""
        if self.timing != "flexible":
            return EXACT
        return Timing(
            "flexible",
            DEFAULT_WINDOW_MINUTES if self.early_minutes is None else self.early_minutes,
            DEFAULT_WINDOW_MINUTES if self.late_minutes is None else self.late_minutes,
        )


DEFAULT_WINDOW_MINUTES = 15


@dataclass(frozen=True)
class Timing:
    """When a routine's run may start around its time: "exact" at it, "flexible" anywhere from
    `early_minutes` before to `late_minutes` after."""

    kind: Literal["exact", "flexible"]
    early_minutes: int = DEFAULT_WINDOW_MINUTES
    late_minutes: int = DEFAULT_WINDOW_MINUTES


EXACT = Timing("exact")
FLEXIBLE = Timing("flexible")


_COLUMNS = ",".join(
    "COALESCE(converted_instruction,instruction)" if field == "instruction" else field
    for field in Routine.__dataclass_fields__
)
_FINISHED = ",".join("?" * len(TASKS.group("finished")))
RUNS_APART_SECONDS = 300
HISTORY_RUNS = 50

type RoutineOrigin = Literal["routine", "task_continuation", "atlas_initiated"]


@dataclass(frozen=True)
class MadeBy:
    """Who made a routine: the user for `origin` "routine"; otherwise Atlas, continuing
    `continues_task_id`: for "task_continuation" the user's own task it finishes, for
    "atlas_initiated" the wake-up or check of Atlas's own it follows up."""

    origin: RoutineOrigin
    continues_task_id: str | None

    @property
    def by(self) -> Literal["user", "atlas"]:
        return "user" if self.origin == "routine" else "atlas"


def made_by(database: sqlite3.Connection, routine_id: str) -> MadeBy | None:
    """Who made the routine and, for one Atlas made, the task it continues; None for no routine."""
    row = database.execute(
        "SELECT origin,continues_task_id FROM routines WHERE id=?", (routine_id,)
    ).fetchone()
    return MadeBy(row[0], row[1]) if row else None


def made_by_atlas(
    database: sqlite3.Connection,
    routine_id: str,
    origin: Literal["task_continuation", "atlas_initiated"],
    continues_task_id: str,
) -> None:
    """In the caller's transaction: Atlas made the routine, continuing `continues_task_id`."""
    database.execute(
        "UPDATE routines SET origin=?,continues_task_id=? WHERE id=?",
        (origin, continues_task_id, routine_id),
    )


def ask_in(database: sqlite3.Connection, routine_id: str, session_id: str) -> None:
    """In the caller's transaction: the user asked for the routine in the chat `session_id`. Only
    one of the user's chats counts, and the first chat stays."""
    marks = ",".join("?" for _ in sessions.LISTED_SOURCES)
    database.execute(
        "UPDATE routines SET chat_session_id=? WHERE id=? AND chat_session_id IS NULL AND "
        f"EXISTS (SELECT 1 FROM sessions WHERE id=? AND source IN ({marks}))",
        (session_id, routine_id, session_id, *sorted(sessions.LISTED_SOURCES)),
    )


def asked_in(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The chat the user asked for the routine in (`ask_in`), while it is still there; None for a
    routine made anywhere else."""
    row = database.execute(
        "SELECT r.chat_session_id FROM routines r JOIN sessions s ON s.id=r.chat_session_id "
        "WHERE r.id=?",
        (routine_id,),
    ).fetchone()
    return str(row[0]) if row else None


def trigger(routine: Routine) -> dict[str, object] | None:
    """The routine's trigger as it stands, None for a built-in brief: a one-off's time is its next
    run while one waits, else the time it was saved with; a schedule's zone is the one the user
    named, none while it follows theirs."""
    saved: dict[str, object] = json.loads(routine.trigger_json)
    if not saved:
        return None
    if saved.get("kind") == "schedule" and routine.schedule:
        saved["cron"] = routine.schedule
    if saved.get("kind") == "once" and routine.next_at is not None:
        saved["at"] = routine.next_at
    if saved.get("kind") in {"schedule", "once"}:
        saved["timezone"] = None if routine.follows_rep else routine.timezone
    return saved


def definition(database: sqlite3.Connection, routine: Routine) -> dict[str, object]:
    """The routine as it stands, as a save of it reads it (`RoutineSaveParams`)."""
    return {
        "id": routine.id,
        "expected_revision": routine.revision,
        "name": routine.name,
        "instruction": routine.instruction,
        "trigger": trigger(routine),
        "ends_at": routine.ends_at,
        "max_delay_seconds": routine.max_delay_seconds,
    }


def watches_linear_team(
    routine: Routine, connection_id: str, team_id: str, actions: tuple[str, ...]
) -> bool:
    """Whether the routine starts on these kinds of change (`actions`) to the Linear team's issues,
    through this connection."""
    trigger = json.loads(routine.trigger_json)
    return (
        trigger.get("kind") == "event"
        and trigger.get("source") == "linear.issue"
        and trigger.get("connection_id") == connection_id
        and trigger.get("resource") == team_id
        and sorted(trigger.get("event_kinds") or []) == sorted(actions)
    )


def find(database: sqlite3.Connection, routine_id: str) -> Routine | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM routines WHERE id=?", (routine_id,)).fetchone()
    return Routine(*row) if row else None


def of_task(database: sqlite3.Connection, task_id: str) -> Routine | None:
    """The routine whose run `task_id` is; None for a task no routine started."""
    row = database.execute(
        "SELECT routine_id FROM routine_runs WHERE task_id=?", (task_id,)
    ).fetchone()
    return find(database, row[0]) if row else None


@dataclass(frozen=True)
class RunFor:
    """One run of a routine: `occurrence` is `scheduled:<slot>` on its schedule, `manual:…` for the
    user's Run now, an event's or a fix's otherwise."""

    routine_id: str
    occurrence: str

    @property
    def run_now(self) -> bool:
        return self.occurrence.startswith("manual:")


def run_for(database: sqlite3.Connection, task: tasks.Task) -> RunFor | None:
    """The routine run whose work `task` is (its root's: a Subagent's is its parent's); None for
    work no routine started, or one whose routine is gone."""
    row = database.execute(
        "SELECT r.routine_id,r.occurrence FROM routine_runs r"
        " JOIN routines m ON m.id=r.routine_id WHERE r.task_id=?",
        (tasks.root(database, task).id,),
    ).fetchone()
    return RunFor(row[0], row[1]) if row else None


def users_routines(database: sqlite3.Connection) -> list[Routine]:
    """The routines the user has, as the Routines page lists them: never the routine behind an
    Open item's check, which is Atlas's own."""
    return [
        routine
        for routine in list_routines(database)
        if not database.execute(
            "SELECT 1 FROM open_item_checks WHERE routine_id=?", (routine.id,)
        ).fetchone()
    ]


def list_routines(database: sqlite3.Connection) -> list[Routine]:
    try:
        rows = database.execute(
            f"SELECT {_COLUMNS} FROM routines WHERE deleted=0 ORDER BY created_at DESC"
        ).fetchall()
    except sqlite3.OperationalError:
        base_columns = ",".join(col.strip() for col in _COLUMNS.split(",")[:-4])
        rows = database.execute(
            f"SELECT {base_columns} FROM routines WHERE deleted=0 ORDER BY created_at DESC"
        ).fetchall()
    return [Routine(*row) for row in rows]


def of_teammate(database: sqlite3.Connection, teammate_id: str) -> list[Routine]:
    """Active routines owned by `teammate_id`, newest first."""
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM routines WHERE deleted=0 AND teammate_id=?"
        " ORDER BY created_at DESC",
        (teammate_id,),
    ).fetchall()
    return [Routine(*row) for row in rows]


def set_teammate(database: sqlite3.Connection, routine_id: str, teammate_id: str | None) -> None:
    """Attach a routine to `teammate_id` (or clear it when None)."""
    with transaction(database):
        database.execute("UPDATE routines SET teammate_id=? WHERE id=?", (teammate_id, routine_id))


def bind_teammate(
    database: sqlite3.Connection, routine_id: str, teammate_id: str, chat_session_id: str
) -> None:
    """Attach a routine to `teammate_id` and its persistent `chat_session_id`."""
    with transaction(database):
        database.execute(
            "UPDATE routines SET teammate_id=?, chat_session_id=? WHERE id=?",
            (teammate_id, chat_session_id, routine_id),
        )


def save(
    database: sqlite3.Connection,
    *,
    routine_id: str | None,
    name: str,
    instruction: str,
    schedule: str | None,
    timezone: str,
    enabled: bool,
    next_at: float | None,
    now: float,
    max_delay_seconds: int = 3600,
    trigger_json: str = "{}",
    ends_at: float | None = None,
    follows_rep: bool = True,
    timing: Timing | None = None,
    description: str | None = None,
) -> Routine:
    """Save the routine (a new one when `routine_id` is new), a further revision of it otherwise. A
    save that gives no `timing` keeps the routine's (exact for a new routine); one that gives no
    `description` keeps it while the instruction stays, and clears it when the instruction
    changed."""
    routine_id = routine_id or uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO routines "
            "(id,name,instruction,schedule,timezone,enabled,next_at,deleted,created_at,"
            "max_delay_seconds,trigger_json,ends_at,follows_rep,requirements_json,"
            "timing,early_minutes,late_minutes,description)"
            " VALUES (?,?,?,?,?,?,?,0,?,?,?,?,?,?,?,?,?,?) "
            "ON CONFLICT(id) DO UPDATE SET name=excluded.name,instruction=excluded.instruction,"
            "schedule=excluded.schedule,timezone=excluded.timezone,enabled=excluded.enabled,"
            "next_at=excluded.next_at,max_delay_seconds=excluded.max_delay_seconds,"
            "revision=routines.revision+1,trigger_json=excluded.trigger_json,"
            "converted_instruction=NULL,"
            "ends_at=excluded.ends_at,follows_rep=excluded.follows_rep,"
            "requirements_json=excluded.requirements_json,"
            "timing=COALESCE(excluded.timing,routines.timing),"
            "early_minutes=COALESCE(excluded.early_minutes,routines.early_minutes),"
            "late_minutes=COALESCE(excluded.late_minutes,routines.late_minutes),"
            # SQLite's upsert SET reads the row as it was, before this save.
            "description=CASE WHEN excluded.description IS NOT NULL THEN excluded.description "
            "WHEN COALESCE(routines.converted_instruction,routines.instruction)"
            "=excluded.instruction THEN routines.description END,"
            "description_tries=CASE WHEN excluded.description IS NOT NULL OR "
            "COALESCE(routines.converted_instruction,routines.instruction)<>excluded.instruction "
            "THEN 0 ELSE routines.description_tries END",
            (
                routine_id,
                name,
                instruction,
                schedule,
                timezone,
                enabled,
                next_at,
                now,
                max_delay_seconds,
                trigger_json,
                ends_at,
                follows_rep,
                _as_the_release_before_reads(trigger_json),
                timing and timing.kind,
                timing and timing.early_minutes,
                timing and timing.late_minutes,
                description,
            ),
        )
        task_folders.of_routine(database, routine_id, name, now=now)
    found = find(database, routine_id)
    assert found is not None
    return found


def _as_the_release_before_reads(trigger_json: str) -> str:
    trigger = json.loads(trigger_json)
    if trigger.get("kind") == "github":
        selector: dict[str, object] = {
            "source": "github",
            "resource": trigger.get("repo"),
            "event_kinds": [],
        }
        return json.dumps({"connection_ids": [], "event_selectors": [selector]})
    if trigger.get("kind") != "event":
        return "{}"
    if trigger["source"] == "custom.webhook":
        return json.dumps({"sources": ["custom.webhook"]})
    selector = {key: trigger.get(key) for key in ("source", "connection_id", "resource")}
    return json.dumps(
        {
            "connection_ids": [trigger["connection_id"]] if trigger.get("connection_id") else [],
            "event_selectors": [{**selector, "event_kinds": trigger.get("event_kinds") or []}],
            **(
                {"sources": [f"linear.issue:{trigger['resource']}:" + ",".join(kinds)]}
                if trigger["source"] == "linear.issue"
                and (kinds := sorted(trigger.get("event_kinds") or []))
                else {}
            ),
        }
    )


def runs(database: sqlite3.Connection, routine_id: str) -> list[tasks.Task]:
    """The routine's latest `HISTORY_RUNS` runs, newest first; a skipped occurrence is not a run."""
    ids = [
        row[0]
        for row in database.execute(
            (
                "SELECT task_id FROM routine_runs WHERE routine_id=? AND task_id IS NOT NULL "
                "ORDER BY scheduled_at DESC, rowid DESC LIMIT ?"
            ),
            (routine_id, HISTORY_RUNS),
        )
    ]
    return [task for task_id in ids if (task := tasks.find(database, task_id))]


def newest_runs(database: sqlite3.Connection, routine_id: str) -> tuple[list[tasks.Task], bool]:
    """Of `runs`, the one begun last and each unfinished one, and whether that left any out."""
    listed = database.execute(
        "SELECT t.id,t.status,t.created_at FROM (SELECT task_id,scheduled_at,rowid AS place "
        "FROM routine_runs WHERE routine_id=? AND task_id IS NOT NULL "
        "ORDER BY scheduled_at DESC,rowid DESC LIMIT ?) r JOIN tasks t ON t.id=r.task_id "
        "ORDER BY r.scheduled_at DESC,r.place DESC",
        (routine_id, HISTORY_RUNS),
    ).fetchall()
    if not listed:
        return [], False
    newest = max(listed, key=lambda run: run[2])[0]
    finished = TASKS.group("finished")
    kept = [run[0] for run in listed if run[0] == newest or run[1] not in finished]
    found = [task for task_id in kept if (task := tasks.find(database, task_id))]
    return found, len(kept) < len(listed)


def set_muted(
    database: sqlite3.Connection, routine_id: str, *, muted: bool, now: float
) -> Routine | None:
    """Mute or unmute a routine's normal delivery without pausing it."""
    _ = now
    with transaction(database):
        changed = database.execute(
            "UPDATE routines SET muted=?,revision=revision+1 WHERE id=? AND deleted=0",
            (int(muted), routine_id),
        ).rowcount
    return find(database, routine_id) if changed else None


def set_stop_reason(
    database: sqlite3.Connection,
    routine_id: str,
    reason: str | None,
    note: str | None,
    now: float,
) -> None:
    """Record or clear why a routine was paused or deleted."""
    _ = now
    cleaned_note = note.strip() if isinstance(note, str) else None
    with transaction(database):
        database.execute(
            "UPDATE routines SET stop_reason=?,stop_note=? WHERE id=?",
            (reason, cleaned_note or None, routine_id),
        )


def run_counts_by_routine(
    database: sqlite3.Connection, routine_ids: Sequence[str] | None = None
) -> dict[str, tuple[int, int]]:
    """Total executed runs and failed runs per routine, including expired run records."""
    if routine_ids is not None:
        if not routine_ids:
            return {}
        marks = ",".join("?" * len(routine_ids))
        params: tuple[str, ...] = (*routine_ids, *routine_ids)
        where_live = f"AND r.routine_id IN ({marks})"
        where_expired = f"AND e.routine_id IN ({marks})"
    else:
        params = ()
        where_live = ""
        where_expired = ""
    rows = database.execute(
        "SELECT routine_id, COUNT(*), SUM(failed) FROM ("
        "SELECT r.routine_id, r.task_id, CASE WHEN t.status='failed' THEN 1 ELSE 0 END AS failed "
        f"FROM routine_runs r JOIN tasks t ON t.id=r.task_id WHERE r.task_id IS NOT NULL "
        f"{where_live} "
        "UNION ALL "
        "SELECT e.routine_id, e.task_id, CASE WHEN e.ended='failed' THEN 1 ELSE 0 END AS failed "
        "FROM expired_routine_runs e WHERE e.task_id NOT IN (SELECT id FROM tasks) "
        f"{where_expired}"
        ") GROUP BY routine_id",
        params,
    ).fetchall()
    return {str(row[0]): (int(row[1]), int(row[2] or 0)) for row in rows}


def last_run(
    database: sqlite3.Connection, routine_id: str, *, other_than: str | None = None
) -> tasks.Task | None:
    """The routine's newest run but `other_than` (the run asking); None when it never ran."""
    row = database.execute(
        "SELECT task_id FROM routine_runs WHERE routine_id=? AND task_id IS NOT NULL "
        "AND task_id IS NOT ? ORDER BY scheduled_at DESC,rowid DESC LIMIT 1",
        (routine_id, other_than),
    ).fetchone()
    return tasks.find(database, row[0]) if row else None


def unfinished(database: sqlite3.Connection, routine_id: str) -> list[tasks.Task]:
    """Every run of the routine not yet finished, newest first, however long its history."""
    return [
        task
        for (task_id,) in database.execute(
            "SELECT r.task_id FROM routine_runs r JOIN tasks t ON t.id=r.task_id "
            f"WHERE r.routine_id=? AND t.status NOT IN ({_FINISHED}) "
            "ORDER BY r.scheduled_at DESC,r.rowid DESC",
            (routine_id, *TASKS.group("finished")),
        ).fetchall()
        if (task := tasks.find(database, task_id))
    ]


def active(database: sqlite3.Connection, routine_id: str) -> tasks.Task | None:
    """The routine's newest unfinished run; None once every run has finished."""
    return next(iter(unfinished(database, routine_id)), None)


def last_started(database: sqlite3.Connection, routine_id: str) -> float | None:
    """When the routine's latest run started (its first message built, else its admission); None
    when it never ran."""
    row = database.execute(
        "SELECT MAX(COALESCE(s.built_at, r.scheduled_at)) FROM routine_runs r "
        "LEFT JOIN routine_run_starts s ON s.task_id=r.task_id "
        "WHERE r.routine_id=? AND r.task_id IS NOT NULL",
        (routine_id,),
    ).fetchone()
    return float(row[0]) if row and row[0] is not None else None


def too_soon(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Whether a run a change started waits to begin because the routine's run before it started
    less than `RUNS_APART_SECONDS` ago; meanwhile further changes join it (`attach`). Never a
    brief's."""
    row = database.execute(
        "SELECT MAX(COALESCE(s.built_at, previous.scheduled_at)) FROM routine_runs own "
        "JOIN tasks t ON t.id=own.task_id "
        "JOIN routine_runs previous ON previous.routine_id=own.routine_id "
        "AND previous.rowid<own.rowid AND previous.task_id IS NOT NULL "
        "LEFT JOIN routine_run_starts s ON s.task_id=previous.task_id "
        "WHERE own.task_id=? AND t.trigger='event' AND own.routine_id NOT LIKE 'brief:%'",
        (task_id,),
    ).fetchone()
    return bool(row and row[0] is not None and now < row[0] + RUNS_APART_SECONDS)


def attachable(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The routine's run a change started that hasn't begun yet (its first message not built),
    which a further change joins instead of queuing another run; None when there is none."""
    row = database.execute(
        "SELECT r.task_id FROM routine_runs r JOIN tasks t ON t.id=r.task_id "
        "JOIN routine_run_starts s ON s.task_id=r.task_id "
        "WHERE r.routine_id=? AND t.trigger='event' AND t.stop_requested=0 "
        f"AND s.built_at IS NULL AND t.status NOT IN ({_FINISHED}) ORDER BY r.rowid LIMIT 1",
        (routine_id, *TASKS.group("finished")),
    ).fetchone()
    return str(row[0]) if row else None


def attach(
    database: sqlite3.Connection,
    routine_id: str,
    task_id: str,
    occurrence: str,
    what_changed: str,
    now: float,
) -> None:
    """In the caller's transaction: the change `occurrence` joins the waiting run `task_id`."""
    database.execute(
        "INSERT INTO routine_run_changes(routine_id,occurrence,task_id,what_changed,attached_at) "
        "VALUES(?,?,?,?,?)",
        (routine_id, occurrence, task_id, what_changed, now),
    )


def attached(database: sqlite3.Connection, task_id: str) -> list[str]:
    """What each change that joined the run said, in the order they joined."""
    return [
        row[0]
        for row in database.execute(
            "SELECT what_changed FROM routine_run_changes WHERE task_id=? "
            "ORDER BY attached_at,rowid",
            (task_id,),
        )
    ]


def advance(database: sqlite3.Connection, routine_id: str, next_at: float | None) -> None:
    database.execute(
        (
            "UPDATE routines SET next_at=?,enabled=CASE WHEN ? IS NULL THEN 0 "
            "ELSE enabled END WHERE id=?"
        ),
        (next_at, next_at, routine_id),
    )


def keep_clock(
    database: sqlite3.Connection, routine_id: str, timezone: str, next_at: float | None
) -> None:
    with transaction(database):
        database.execute(
            "UPDATE routines SET timezone=?,next_at=? WHERE id=?", (timezone, next_at, routine_id)
        )


def skip(
    database: sqlite3.Connection, routine_id: str, at: float, occurrence: str, reason: str
) -> None:
    database.execute(
        "INSERT OR IGNORE INTO routine_runs VALUES (?,NULL,?,?,?)",
        (routine_id, at, occurrence, reason),
    )


def skipped(database: sqlite3.Connection, routine_id: str) -> list[dict[str, object]]:
    return [
        {"at": row[0], "reason": row[1]}
        for row in database.execute(
            (
                "SELECT scheduled_at,skip_reason FROM routine_runs WHERE "
                "routine_id=? AND skip_reason IS NOT NULL ORDER BY scheduled_at "
                "DESC LIMIT 50"
            ),
            (routine_id,),
        )
    ]


def blocked(database: sqlite3.Connection, task_id: str, *, now: float) -> bool:
    """Whether the routine's ready run `task_id` waits: its routine's Pause or Stop holds it, an
    earlier run of the routine is unfinished, or another of its runs is at work. A run whose lease
    ran out at `now` is at work no more."""
    requested_brief = database.execute(
        "SELECT 1 FROM briefs b JOIN tasks t ON t.id=b.task_id "
        "WHERE b.task_id=? AND t.trigger<>'event'",
        (task_id,),
    ).fetchone()
    if routine_states.run_fence(database, task_id) is not None and not requested_brief:
        return True
    if database.execute("SELECT 1 FROM briefs WHERE task_id=?", (task_id,)).fetchone():
        return False
    return (
        database.execute(
            "SELECT 1 FROM routine_runs own JOIN routine_runs other ON "
            "own.routine_id=other.routine_id "
            "JOIN tasks ON other.task_id=tasks.id WHERE own.task_id=? AND "
            f"(other.rowid<own.rowid AND tasks.status NOT IN {TASKS.sql('finished')} "
            "OR other.rowid>own.rowid AND tasks.status='running' AND tasks.lease_until>?) "
            "LIMIT 1",
            (task_id, now),
        ).fetchone()
        is not None
    )


@dataclass(frozen=True)
class RunStart:
    """Why a run started, in Atlas's words, and the change that started it (None for none);
    `built_at` is when its first message was built, None until it starts."""

    because: str
    what_changed: str | None
    built_at: float | None


def record_start(
    database: sqlite3.Connection, task_id: str, because: str, what_changed: str | None
) -> None:
    """In the caller's transaction: why the run `task_id` was admitted."""
    database.execute(
        "INSERT INTO routine_run_starts(task_id,because,what_changed) VALUES(?,?,?)",
        (task_id, because, what_changed),
    )


def start_of(database: sqlite3.Connection, task_id: str) -> RunStart | None:
    """Why the run started; None for work no routine admission recorded (a brief, an older run)."""
    row = database.execute(
        "SELECT because,what_changed,built_at FROM routine_run_starts WHERE task_id=?",
        (task_id,),
    ).fetchone()
    return RunStart(*row) if row else None


def started(database: sqlite3.Connection, task_id: str, now: float) -> None:
    """In the caller's transaction: the run's first message was built at `now`."""
    database.execute("UPDATE routine_run_starts SET built_at=? WHERE task_id=?", (now, task_id))


def memory_scope(database: sqlite3.Connection, routine: Routine) -> str:
    """The scope the routine's memory belongs to: its instruction, what its trigger watches (not
    when it runs). A change to either starts its memory afresh."""
    return routine_memory.scope(
        routine.instruction, routine_memory.watched(json.loads(routine.trigger_json))
    )


def fails_quietly(database: sqlite3.Connection, task_id: str, now: float) -> bool:
    """Whether the failed run `task_id` ends quiet in its routine's history, with no card: only when
    its routine runs again by itself. One that failed before the model answered is shown, once, when
    the run before it failed too and no card of the routine is stuck yet."""
    routine = of_task(database, task_id)
    if (
        routine is None
        or routine.deleted
        or not routine.enabled
        or routine.id.startswith("brief:")
        or (routine.ends_at is not None and routine.ends_at <= now)
        or not (
            routine.schedule or json.loads(routine.trigger_json).get("kind") in {"event", "github"}
        )
    ):
        return False
    if database.execute(
        "SELECT 1 FROM messages WHERE task_id=? AND role='assistant' LIMIT 1", (task_id,)
    ).fetchone():
        return True
    before = database.execute(
        "SELECT t.status FROM routine_runs r JOIN tasks t ON t.id=r.task_id "
        "WHERE r.routine_id=? AND r.rowid<(SELECT rowid FROM routine_runs WHERE task_id=?) "
        f"AND t.status IN {TASKS.sql('ran_to_an_end')} ORDER BY r.rowid DESC LIMIT 1",
        (routine.id, task_id),
    ).fetchone()
    if before is None or before[0] != "failed":
        return True
    return (
        database.execute(
            "SELECT 1 FROM stuck_cards s JOIN execution_cards c ON c.task_id=s.task_id "
            "WHERE c.routine_id=?",
            (routine.id,),
        ).fetchone()
        is not None
    )


def finished_run_sessions(database: sqlite3.Connection) -> list[str]:
    """The sessions of every finished run of a routine but a brief, its Subagents' with it."""
    rows = database.execute(
        "WITH RECURSIVE family(root,id,session_id,status) AS ("
        "SELECT t.id,t.id,t.session_id,t.status FROM routine_runs r JOIN tasks t ON t.id=r.task_id "
        "WHERE r.routine_id NOT LIKE 'brief:%' UNION ALL "
        "SELECT f.root,t.id,t.session_id,t.status FROM tasks t JOIN family f ON t.parent_id=f.id) "
        "SELECT DISTINCT session_id FROM family WHERE root IN (SELECT root FROM family "
        f"GROUP BY root HAVING SUM(status NOT IN ({_FINISHED}))=0) "
        "AND root NOT IN (SELECT task_id FROM stuck_cards)",
        TASKS.group("finished"),
    ).fetchall()
    return [row[0] for row in rows]


def forget_finished_runs(database: sqlite3.Connection) -> None:
    """Forget what each finished run of a routine read and saved, with the changes that started or
    joined it; its session and task stay, and a run not finished keeps everything
    (docs/adr/2026-10-31-forget-everything-takes-atlass-wake-ups.md)."""
    found = [(session_id,) for session_id in finished_run_sessions(database)]
    with transaction(database):
        database.executemany(
            "DELETE FROM task_steps WHERE task_id IN (SELECT id FROM tasks WHERE session_id=?)",
            found,
        )
        database.executemany("DELETE FROM messages WHERE session_id=?", found)
        database.executemany(
            "UPDATE routine_run_starts SET what_changed=NULL WHERE what_changed IS NOT NULL "
            "AND task_id IN (SELECT id FROM tasks WHERE session_id=?)",
            found,
        )
        database.executemany(
            "UPDATE routine_run_changes SET what_changed='' WHERE what_changed!='' "
            "AND task_id IN (SELECT id FROM tasks WHERE session_id=?)",
            found,
        )


FORGETTING = (
    Step(
        "finished routine runs",
        Phase.AFTER_THE_SESSIONS,
        lambda forgetting: forget_finished_runs(forgetting.database),
    ),
)
