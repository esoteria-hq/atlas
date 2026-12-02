"""Independent routine origins, scoped lifecycle and durable scheduling identities."""

import json
import sqlite3
from collections.abc import Callable, Collection
from dataclasses import dataclass
from typing import Any

from atlas.store import routine_states
from atlas.store.lifecycles import ROUTINE_AUTOMATION, TASKS, RoutineState


@dataclass(frozen=True)
class Automation:
    subject: str
    reason: str
    goal: str
    explicit_timing: bool
    completion_condition: str
    unbounded: bool
    state: RoutineState


@dataclass(frozen=True)
class Origin:
    creator_task_id: str
    owner_task_id: str
    source_routine_id: str | None
    request: str
    trigger: str
    created_at: float
    active: bool = True


def find(database: sqlite3.Connection, routine_id: str) -> Automation | None:
    row = database.execute(
        "SELECT subject,reason,goal,explicit_timing,completion_condition,unbounded,state "
        "FROM routine_automation WHERE routine_id=?",
        (routine_id,),
    ).fetchone()
    return Automation(*row) if row else None


def scope(database: sqlite3.Connection, routine_id: str) -> dict[str, Any]:
    """What an automatic routine was scheduled with (`scope_json`): the limits it carries down
    (`authority_limits`); {} for a routine the user made. An older row's `requirements` and
    `allowed_tools` are read by nothing: a run has its toolset's tools and a routine is its four
    fields (docs/adr/2026-10-29-routine-runs-get-chats-tools.md)."""
    row = database.execute(
        "SELECT scope_json FROM routine_automation WHERE routine_id=?", (routine_id,)
    ).fetchone()
    return json.loads(row[0]) if row else {}


def origins(database: sqlite3.Connection, routine_id: str) -> list[Origin]:
    return [
        Origin(*row)
        for row in database.execute(
            "SELECT creator_task_id,owner_task_id,source_routine_id,request,trigger,created_at,"
            "active "
            "FROM routine_origins WHERE routine_id=? ORDER BY created_at,creator_task_id LIMIT 32",
            (routine_id,),
        )
    ]


def dispatched(database: sqlite3.Connection, key: str) -> str | None:
    row = database.execute(
        "SELECT routine_id FROM routine_schedule_dispatches WHERE dispatch_key=?", (key,)
    ).fetchone()
    return row[0] if row else None


def matching(database: sqlite3.Connection, key: str) -> str | None:
    row = database.execute(
        "SELECT routine_id FROM routine_automation WHERE match_key=? "
        "ORDER BY state='active' DESC LIMIT 1",
        (key,),
    ).fetchone()
    return row[0] if row else None


def add_origin(database: sqlite3.Connection, routine_id: str, origin: Origin, key: str) -> None:
    """Add a bounded acyclic origin and dispatch identity in the caller's save transaction."""
    count = database.execute(
        "SELECT count(*),max(creator_task_id=?) FROM routine_origins WHERE routine_id=?",
        (origin.creator_task_id, routine_id),
    ).fetchone()
    if count[0] >= 32 and not count[1]:
        raise ValueError(
            "This routine has 32 retained origins; review its saved goal before adding more."
        )
    if origin.source_routine_id:
        cycle = database.execute(
            "WITH RECURSIVE ancestors(id) AS (SELECT ? UNION SELECT o.source_routine_id "
            "FROM routine_origins o JOIN ancestors a ON o.routine_id=a.id "
            "WHERE o.source_routine_id IS NOT NULL AND o.active=1) "
            "SELECT 1 FROM ancestors WHERE id=?",
            (origin.source_routine_id, routine_id),
        ).fetchone()
        if cycle:
            raise ValueError(
                "Move this goal's own routine with routine update; derived routines cannot "
                "form a cycle."
            )
        ancestors = database.execute(
            "WITH RECURSIVE ancestors(id) AS (SELECT ? UNION SELECT o.source_routine_id "
            "FROM routine_origins o JOIN ancestors a ON o.routine_id=a.id "
            "WHERE o.active=1 AND o.source_routine_id IS NOT NULL) SELECT count(*) FROM ancestors",
            (origin.source_routine_id,),
        ).fetchone()
        if ancestors[0] >= 32:
            raise ValueError(
                "Continue this goal by updating its own routine instead of another derived chain."
            )
    database.execute(
        "INSERT OR IGNORE INTO routine_origins(routine_id,creator_task_id,owner_task_id,"
        "source_routine_id,dispatch_key,request,trigger,created_at) VALUES(?,?,?,?,?,?,?,?)",
        (
            routine_id,
            origin.creator_task_id,
            origin.owner_task_id,
            origin.source_routine_id,
            key,
            origin.request,
            origin.trigger,
            origin.created_at,
        ),
    )
    database.execute(
        "INSERT OR IGNORE INTO routine_schedule_dispatches VALUES(?,?)", (key, routine_id)
    )


def save(
    database: sqlite3.Connection,
    routine_id: str,
    automation: Automation,
    scope_json: str,
    match_key: str,
    origin: Origin,
    dispatch_key: str,
) -> None:
    """Save metadata and its first origin atomically inside the caller's definition transaction.
    Atlas made the routine, continuing the root task the origin names (`routines.made_by`)."""
    _made_from(database, routine_id, origin.owner_task_id)
    database.execute(
        "INSERT INTO routine_automation(routine_id,subject,reason,goal,scope_json,match_key,"
        "explicit_timing,completion_condition,unbounded,state) "
        "VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            routine_id,
            automation.subject,
            automation.reason,
            automation.goal,
            scope_json,
            match_key,
            automation.explicit_timing,
            automation.completion_condition,
            automation.unbounded,
            automation.state,
        ),
    )
    add_origin(database, routine_id, origin, dispatch_key)
    if automation.subject.startswith("campaign:"):
        from atlas.store import campaigns, tasks

        campaign_id = automation.subject.removeprefix("campaign:")
        task = tasks.find(database, origin.creator_task_id)
        if task and campaigns.find(database, campaign_id):
            campaigns.link_task(database, campaign_id, task)


def _made_from(database: sqlite3.Connection, routine_id: str, root_id: str) -> None:
    """Atlas's routine continues the root task `root_id`: a check finishing a task the user
    asked for (or a routine run of theirs) continues it, one from a check that was itself such a
    continuation the task that one continues; one from Atlas's own work stays Atlas's own."""
    from atlas.store import execution_cards, round_started, routines

    round_started.routine_set_up(database, routine_id, root_id)
    started = execution_cards.origin(database, root_id)
    if started.origin == "atlas_initiated":
        routines.made_by_atlas(database, routine_id, "atlas_initiated", root_id)
    elif started.origin == "task_continuation" and started.continues_task_id:
        routines.made_by_atlas(database, routine_id, "task_continuation", started.continues_task_id)
    else:
        routines.made_by_atlas(database, routine_id, "task_continuation", root_id)


def merge_limits(database: sqlite3.Connection, routine_id: str, scope_json: str) -> None:
    """Reuse intersects every origin's limits; equivalent requests never add capabilities."""
    merged = scope(database, routine_id)
    merged["authority_limits"] = list(
        dict.fromkeys(
            [
                *merged.get("authority_limits", []),
                *json.loads(scope_json).get("authority_limits", []),
            ]
        )
    )
    if len(json.dumps(merged)) > 24000:
        raise ValueError("This goal has too much retained scope; simplify its saved definition.")
    database.execute(
        "UPDATE routine_automation SET scope_json=? WHERE routine_id=?",
        (json.dumps(merged, sort_keys=True), routine_id),
    )


def stop_derived(
    database: sqlite3.Connection, task_ids: list[str], now: float, *, keep_open_items: bool = False
) -> list[str]:
    """Stop same-goal scheduled descendants atomically, without deleting retained results. With
    `keep_open_items`, a routine serving an Open item (its check, or one tied to it) belongs to
    the item and keeps running."""
    affected: set[str] = set()
    stopped: set[str] = set()
    pending = list(task_ids)
    while pending:
        task_id = pending.pop()
        rows = database.execute(
            "SELECT routine_id FROM routine_origins WHERE active=1 "
            "AND (creator_task_id=? OR owner_task_id=?)",
            (task_id, task_id),
        ).fetchall()
        for row in rows:
            if row[0] in affected or keep_open_items and _serves_an_open_item(database, row[0]):
                continue
            affected.add(row[0])
            ids = stop_tree(database, row[0], now)
            stopped.update(ids)
            pending.extend(ids)
    return list(stopped)


def _serves_an_open_item(database: sqlite3.Connection, routine_id: str) -> bool:
    """Whether the routine is a still-open Open item's check, or tied to one."""
    return (
        database.execute(
            "SELECT 1 FROM open_item_checks c JOIN open_items i ON i.id=c.item_id "
            "WHERE c.routine_id=? AND i.status='open' "
            "UNION ALL SELECT 1 FROM open_item_routines l JOIN open_items i ON i.id=l.item_id "
            "WHERE l.routine_id=? AND l.stopped_at IS NULL AND i.status='open' LIMIT 1",
            (routine_id, routine_id),
        ).fetchone()
        is not None
    )


# Why a stuck card ends when the rep stops its routine (`stuck_cards.ended`).
STOPPED = "Its routine was stopped."


def stop_tree(
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    *,
    why: str = STOPPED,
    keeping: Collection[str] = (),
) -> list[str]:
    """In the caller's transaction, fence derived work and return IDs to revoke; retain results;
    the tasks in `keeping` (the run ending its own routine) carry on. Each stuck card of these
    routines ends as the result saying so, for `why`: no fix can carry its work on any more."""
    rows = database.execute(
        "WITH RECURSIVE derived(id) AS (SELECT ? UNION SELECT o.routine_id FROM routine_origins o "
        "JOIN derived d ON o.source_routine_id=d.id WHERE o.active=1) SELECT id FROM derived",
        (routine_id,),
    ).fetchall()
    stopped: set[str] = set()
    for row in rows:
        stopped.update(stop_routine(database, row[0], now, why=why, keeping=keeping))
    return list(stopped)


def stop_routine(
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    *,
    why: str = STOPPED,
    keeping: Collection[str] = (),
) -> list[str]:
    """Stop the routine (`routine_states.stop`) and its outstanding occurrence families but the
    tasks in `keeping`; return affected task IDs."""
    routine_states.stop(database, routine_id, keeping=keeping)
    return stop_occurrences(database, routine_id, now, why=why, keeping=keeping)


def stop_occurrences(
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    *,
    why: str = STOPPED,
    keeping: Collection[str] = (),
) -> list[str]:
    """Cancel outstanding occurrence families and release held results, their delivery time now
    (`execution_cards.deliver_due`), retaining the definition; the tasks in `keeping` (the run
    making the change, ending its own routine) carry on.

    Stuck cards end too; restoring a soft-deleted routine never revives this canceled work.
    """
    database.execute(
        "UPDATE execution_cards SET deliver_at=? WHERE routine_id=? AND visible=0 AND deliver_at>?",
        (now, routine_id, now),
    )
    database.execute(
        "UPDATE tasks SET paused_by_routine=NULL WHERE paused_by_routine=?", (routine_id,)
    )
    rows = database.execute(
        "WITH RECURSIVE family(id) AS (SELECT task_id FROM routine_runs WHERE routine_id=? "
        "AND task_id IS NOT NULL UNION SELECT t.id FROM tasks t JOIN family f ON t.parent_id=f.id) "
        "SELECT t.id FROM tasks t JOIN family f ON t.id=f.id "
        f"WHERE t.status NOT IN {TASKS.sql('finished')}",
        (routine_id,),
    ).fetchall()
    ids = [row[0] for row in rows if row[0] not in keeping]
    for task_id in ids:
        database.execute(
            "INSERT OR IGNORE INTO task_revocations SELECT id,epoch,session_id,trigger "
            "FROM tasks WHERE id=?",
            (task_id,),
        )
        database.execute(
            "UPDATE tasks SET stop_requested=1,status='stopped',wait_reason=NULL,"
            "owner=NULL,lease_until=0,updated_at=? WHERE id=?",
            (now, task_id),
        )
    from atlas.store import stuck_cards

    for (card_id,) in database.execute(
        "SELECT s.task_id FROM stuck_cards s JOIN execution_cards c ON c.task_id=s.task_id "
        "WHERE c.routine_id=?",
        (routine_id,),
    ).fetchall():
        stuck_cards.ended(database, card_id, why, now)
    return ids


def pause_tree(
    database: sqlite3.Connection, routine_id: str, now: float, *, keeping: Collection[str] = ()
) -> list[str]:
    """Pause derived schedules and remember which started occurrences may resume; the tasks in
    `keeping` (the run pausing its own routine) carry on."""
    rows = database.execute(
        "WITH RECURSIVE derived(id) AS (SELECT ? UNION SELECT o.routine_id FROM routine_origins o "
        "JOIN derived d ON o.source_routine_id=d.id WHERE o.active=1) SELECT id FROM derived",
        (routine_id,),
    ).fetchall()
    stopped: list[str] = []
    for row in rows:
        if not routine_states.pause(database, row[0]):
            continue
        database.execute(
            "UPDATE execution_cards SET delivery_paused=1 WHERE routine_id=? AND visible=0",
            (row[0],),
        )
        automated = find(database, row[0])
        if automated is None or automated.state != "paused":
            continue
        active = database.execute(
            "WITH RECURSIVE family(id) AS (SELECT task_id FROM routine_runs WHERE routine_id=? "
            "AND task_id IS NOT NULL UNION SELECT t.id FROM tasks t JOIN family f "
            "ON t.parent_id=f.id) "
            "SELECT t.id,t.status FROM tasks t JOIN family f ON t.id=f.id "
            f"WHERE t.status IN {TASKS.sql('unfinished')}",
            (row[0],),
        ).fetchall()
        for task_id, state in active:
            if task_id in keeping:
                continue
            database.execute(
                "INSERT OR IGNORE INTO task_revocations SELECT id,epoch,session_id,trigger "
                "FROM tasks WHERE id=?",
                (task_id,),
            )
            database.execute(
                "UPDATE tasks SET status='stopped',stop_requested=1,owner=NULL,lease_until=0,"
                "updated_at=?,paused_by_routine=? WHERE id=?",
                (now, row[0] if state != "ready" else None, task_id),
            )
            stopped.append(task_id)
    return stopped


def resume_tree(
    database: sqlite3.Connection,
    routine_id: str,
    now: float,
    next_occurrence: Callable[[str, str, float], float],
) -> None:
    """Resume paused goals, never explicitly stopped work or missed one-off slots."""
    if blocked_by_origin(database, routine_id):
        raise ValueError("Resume the originating goal first, or save an independent new goal.")
    rows = database.execute(
        "WITH RECURSIVE derived(id) AS (SELECT ? UNION SELECT o.routine_id FROM routine_origins o "
        "JOIN derived d ON o.source_routine_id=d.id WHERE o.active=1) "
        "SELECT r.id,r.schedule,r.timezone,r.next_at,r.ends_at,a.state FROM derived d "
        "JOIN routines r ON r.id=d.id LEFT JOIN routine_automation a ON a.routine_id=r.id",
        (routine_id,),
    ).fetchall()
    for identity, schedule, zone, moment, until, state in rows:
        if state in ROUTINE_AUTOMATION.group("stopped_or_expired"):
            continue
        database.execute(
            "UPDATE routine_progress SET quiet=1 WHERE task_id IN ("
            "SELECT task_id FROM execution_cards WHERE routine_id=? AND visible=0 "
            "AND delivery_paused=1 AND deliver_at<?)",
            (identity, now),
        )
        routine_states.lift_pause(database, identity)
        database.execute(
            "UPDATE execution_cards SET delivery_paused=0,deliver_at=CASE WHEN deliver_at<? "
            "THEN NULL ELSE deliver_at END WHERE routine_id=? AND delivery_paused=1",
            (now, identity),
        )
        if state != "paused":
            continue
        unfinished = database.execute(
            "SELECT 1 FROM tasks WHERE paused_by_routine=? LIMIT 1", (identity,)
        ).fetchone()
        pending = database.execute(
            "SELECT 1 FROM execution_cards WHERE routine_id=? AND visible=0 "
            "AND deliver_at>=? LIMIT 1",
            (identity, now),
        ).fetchone()
        if schedule and (moment is None or moment <= now):
            moment = next_occurrence(schedule, zone, now)
        expired = (
            until is not None
            and until <= now
            or not schedule
            and not unfinished
            and not pending
            and (moment is None or moment <= now)
        )
        routine_states.resume(database, identity, next_at=moment, expired=expired)
        if not expired:
            # Only work the pause still holds comes back, never work that moved on meanwhile.
            for task_id, waiting in database.execute(
                "SELECT id,wait_reason IS NOT NULL FROM tasks WHERE paused_by_routine=?",
                (identity,),
            ).fetchall():
                TASKS.move(
                    database,
                    task_id,
                    "waiting" if waiting else "ready",
                    sources=("stopped",),
                    sets={"stop_requested": 0, "paused_by_routine": None},
                )
            database.execute(
                "UPDATE tasks SET paused_by_routine=NULL WHERE paused_by_routine=?", (identity,)
            )


def blocked_by_origin(database: sqlite3.Connection, routine_id: str) -> bool:
    return (
        database.execute(
            "WITH RECURSIVE ancestors(id) AS (SELECT source_routine_id FROM routine_origins "
            "WHERE routine_id=? AND active=1 AND source_routine_id IS NOT NULL UNION "
            "SELECT o.source_routine_id FROM routine_origins o JOIN ancestors a "
            "ON o.routine_id=a.id "
            "WHERE o.active=1 AND o.source_routine_id IS NOT NULL) "
            "SELECT 1 FROM ancestors a JOIN routine_controls c ON c.routine_id=a.id LIMIT 1",
            (routine_id,),
        ).fetchone()
        is not None
    )


def stop_children(database: sqlite3.Connection, routine_id: str, now: float) -> list[str]:
    """Cancel same-goal descendant routines, preserving the owning goal and retained results."""
    ids: set[str] = set()
    for row in database.execute(
        "SELECT routine_id FROM routine_origins WHERE source_routine_id=? AND active=1",
        (routine_id,),
    ).fetchall():
        ids.update(stop_tree(database, row[0], now))
    return list(ids)


def finish_one_off(database: sqlite3.Connection, routine_id: str) -> None:
    """End consumed one-offs after delivery; watching goals need verified explicit completion."""
    ROUTINE_AUTOMATION.move(
        database,
        routine_id,
        "completed",
        sources=("active",),
        where="completion_condition='' AND unbounded=0 "
        "AND EXISTS (SELECT 1 FROM routines WHERE id=? AND schedule IS NULL AND next_at IS NULL)",
        args=(routine_id,),
    )


def restart_outcome(database: sqlite3.Connection, routine_id: str) -> None:
    """New authenticated direction resumes a pending outcome, keeping inactive origins for audit.

    The caller retains prior source/action limits and must save a fresh future check atomically.
    Ended occurrences are never resumed and the stopped originating goal is not restarted.
    """
    routine_states.renewed(database, routine_id)
    database.execute("UPDATE routine_origins SET active=0 WHERE routine_id=?", (routine_id,))
