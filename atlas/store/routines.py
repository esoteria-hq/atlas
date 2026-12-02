"""Persisted routine definitions, who made each one, and links to durable task executions."""

import json
import sqlite3
import uuid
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
    # The trigger as saved (`RoutineTrigger`): {} for a built-in brief. Its timing is also kept in
    # `schedule`, `timezone` and `next_at`, which the scheduler reads.
    trigger_json: str
    # The routine's end date: no run starts after it, and it ends then (`routine_recovery.expire`).
    ends_at: float | None
    # The routine's clock (`timezone`) moves with the rep's time zone; false when the rep named
    # the zone it keeps.
    follows_rep: bool
    # Its timing (`Timing`); None for a routine saved before timing, which runs exact.
    timing: str | None = None
    early_minutes: int | None = None
    late_minutes: int | None = None
    # What it does, said to the user in plain words: what the app shows of it, never the
    # instruction. None until one is written (`api.routine_descriptions`).
    description: str | None = None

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


# How far before or after its time a flexible routine's run may start unless it says otherwise.
DEFAULT_WINDOW_MINUTES = 15


@dataclass(frozen=True)
class Timing:
    """When a routine's run may start around its time: "exact" at it, "flexible" anywhere from
    `early_minutes` before to `late_minutes` after (`schedules.starts_at`)."""

    kind: Literal["exact", "flexible"]
    early_minutes: int = DEFAULT_WINDOW_MINUTES
    late_minutes: int = DEFAULT_WINDOW_MINUTES


EXACT = Timing("exact")
FLEXIBLE = Timing("flexible")


# A routine converted to four fields runs by its converted instruction until it is next saved
# (202610291300_a_routine_is_four_fields.sql); `instruction` stays as the release before wrote it.
_COLUMNS = ",".join(
    "COALESCE(converted_instruction,instruction)" if field == "instruction" else field
    for field in Routine.__dataclass_fields__
)
_FINISHED = ",".join("?" * len(TASKS.group("finished")))
# The closest two runs of one routine may start, so a mistaken schedule, a burst of changes or a
# run moving its own routine can't run it every minute.
RUNS_APART_SECONDS = 300
# How many of a routine's runs its history lists, newest first; these keep their work however old
# (`finished_work`).
HISTORY_RUNS = 50

# A routine run's origin, as its routine's maker gives it: a routine the user saved or accepted;
# a later check Atlas scheduled to finish a task the user asked for; Atlas's own follow-up.
type RoutineOrigin = Literal["routine", "task_continuation", "atlas_initiated"]


@dataclass(frozen=True)
class MadeBy:
    """Who made a routine. `origin` "routine": the user (they saved it, or accepted Atlas's
    proposal). Otherwise Atlas made it (`UpdateRoutine` with a goal, an Open item's check),
    continuing `continues_task_id`: for "task_continuation" the user's own task it finishes, whose
    directions and limits its runs keep (the first task, when it was scheduled from a check that
    was itself one); for "atlas_initiated" the wake-up or check of Atlas's own it follows up."""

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
    """In the caller's transaction: the user asked for the routine in the chat `session_id`, which
    its runs may open for earlier detail (`asked_in`); nothing of what they find is told there.
    Only one of the user's chats counts (a run's own session or a card's discussion is no chat),
    and the first chat stays."""
    marks = ",".join("?" for _ in sessions.LISTED_SOURCES)
    database.execute(
        "UPDATE routines SET chat_session_id=? WHERE id=? AND chat_session_id IS NULL AND "
        f"EXISTS (SELECT 1 FROM sessions WHERE id=? AND source IN ({marks}))",
        (session_id, routine_id, session_id, *sorted(sessions.LISTED_SOURCES)),
    )


def asked_in(database: sqlite3.Connection, routine_id: str) -> str | None:
    """The chat the user asked for the routine in (`ask_in`), while it is still there; None for a
    routine made anywhere else (the Routines page, an Open item's check, a round). A run's first
    message points to it (`scheduler.first_message`)."""
    row = database.execute(
        "SELECT r.chat_session_id FROM routines r JOIN sessions s ON s.id=r.chat_session_id "
        "WHERE r.id=?",
        (routine_id,),
    ).fetchone()
    return str(row[0]) if row else None


def trigger(routine: Routine) -> dict[str, object] | None:
    """The routine's trigger as it stands (`RoutineTrigger`), None for a built-in brief: a
    one-off's time is its next run while one waits (a run of Atlas's may have moved it), else the
    time it was saved with; a schedule's zone is the one the user named, none while it follows
    theirs."""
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
    """The routine as it stands, as a save of it reads it (`RoutineSaveParams`): what a run is
    admitted with, and what a change to it starts from."""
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
    """Whether the routine starts on these kinds of change (`actions`) to the Linear team's
    issues, through this connection: the binding an admin sets up delivers them."""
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
    """One run of a routine and what it ran for: the routine and its occurrence, as the scheduler
    recorded it (`scheduled:<slot>` on its schedule, `manual:…` for the user's Run now, an
    event's or a fix's otherwise)."""

    routine_id: str
    occurrence: str

    @property
    def run_now(self) -> bool:
        """The user pressed Run now: their ask."""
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
    return [
        Routine(*row)
        for row in database.execute(
            f"SELECT {_COLUMNS} FROM routines WHERE deleted=0 ORDER BY created_at DESC"
        )
    ]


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
    """Save the routine (a new one when `routine_id` is new), a further revision of it otherwise.
    `trigger_json` is its trigger as saved; the scheduler runs it by `schedule` and `next_at`, at
    `timing`, which a save that gives none keeps (exact for a new routine). A save that gives no
    `description` keeps the routine's while its instruction stays, and clears it when the
    instruction changed, so the one shown never describes an instruction it no longer has."""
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
            # Read against the instruction before this save (SET reads the row as it was).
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
        # Its task folder, named once from its first name: a rename keeps it.
        task_folders.of_routine(database, routine_id, name, now=now)
    found = find(database, routine_id)
    assert found is not None
    return found


def _as_the_release_before_reads(trigger_json: str) -> str:
    """An event trigger in the `requirements_json` shape the release before reads, which also
    keeps that table's CHECK letting an event routine with no next run stay on; {} for any other.
    Nothing here reads it (202610291300_a_routine_is_four_fields.sql)."""
    trigger = json.loads(trigger_json)
    if trigger.get("kind") == "github":
        # A selector no change of that release's matches, so the routine stays on there and
        # starts nothing.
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
    brief's: each of its occurrences is a meeting of its own, as `blocked` has it."""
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
    """The routine's clock moved to `timezone`, and its next run to `next_at`."""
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
    earlier run of the routine is unfinished, or another of its runs is at work (a later one,
    started while this one was stopped and then tried again). A run whose lease ran out at `now`
    (the engine stopped) is at work no more, so the earlier run goes first."""
    requested_brief = database.execute(
        "SELECT 1 FROM briefs b JOIN tasks t ON t.id=b.task_id "
        "WHERE b.task_id=? AND t.trigger<>'event'",
        (task_id,),
    ).fetchone()
    if routine_states.run_fence(database, task_id) is not None and not requested_brief:
        return True
    # Each brief occurrence has independent context; an unanswered brief cannot hold later ones.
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
    """Why a run started, in Atlas's words ("it was due at …"), and the change that started it
    (None for none), kept from its admission; `built_at` is when its first message was built,
    None until it starts."""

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
    """Whether the failed run `task_id` ends quiet in its routine's history, with no card: its
    routine runs again by itself (a schedule or an app event, on and not past its end date), so
    nothing waits on the user and its next run reads the failure in routine memory. A run the
    model answered always does: repairing its routine is the runs' own work. One that failed
    before the model answered (a watched page or feed unreadable in the free pre-check, a run that
    couldn't start) is shown once when the run before it failed too and no card of the routine is
    stuck yet: no run can act on that failure."""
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
    """The sessions of every finished run of a routine but a brief, its Subagents' with it: a
    run whose work, helpers included, has all finished and has no stuck card to try again."""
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
    """Forget everything: what each finished run of a routine read and saved (its messages and
    steps, its Subagents' with them) goes, with the change that started it and each that joined
    it (why it started stays, in Atlas's words). Its session and task stay, as its card, what it
    delivered and the routine's history are theirs; a run at work or waiting on the user, or yet
    to begin, keeps its history and its changes, so a card waiting for the user's yes still works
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
        # Kept without its words: the change's occurrence still keeps it from joining twice.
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
