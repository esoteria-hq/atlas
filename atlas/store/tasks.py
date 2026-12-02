"""Durable tasks, execution ownership and recorded tool outcomes for one profile. The directions
the user gave a task are `task_directions`'; settling its uncertain steps is
`step_reconciliation`'s."""

import json
import sqlite3
import uuid
from dataclasses import dataclass
from typing import Any, Literal, cast

from atlas import config
from atlas.store import execution_cards, routine_memory, routine_states, stuck_cards, waits
from atlas.store.approvals import proposed_by
from atlas.store.db import transaction
from atlas.store.lifecycles import TASKS, TaskStatus
from atlas.store.notifications import record as record_notice
from atlas.tool_names import old_names


@dataclass(frozen=True)
class Task:
    id: str
    session_id: str
    message_id: int
    instruction: str
    trigger: Literal["chat", "compose", "job", "event", "round"]
    toolset: str
    parent_id: str | None
    status: TaskStatus
    wait_reason: str | None
    result: str
    stop_requested: bool
    owner: str | None
    epoch: int
    lease_until: float
    iterations: int
    spent_usd: float
    created_at: float
    updated_at: float
    superseded: bool
    paused_by_routine: str | None = None
    # Main model calls since the rep's latest direction (a Subagent's: its parent's).
    calls_since_direction: int = 0
    # A Subagent's type and the short title its parent gave it; a root task has neither.
    subagent_type: str | None = None
    description: str = ""
    readonly: bool = False


_COLUMNS = ",".join(Task.__dataclass_fields__)


def find(database: sqlite3.Connection, task_id: str) -> Task | None:
    row = database.execute(f"SELECT {_COLUMNS} FROM tasks WHERE id=?", (task_id,)).fetchone()
    return Task(*row) if row else None


def list_tasks(database: sqlite3.Connection, session_id: str | None = None) -> list[Task]:
    where, args = (" WHERE session_id=?", (session_id,)) if session_id else ("", ())
    rows = database.execute(f"SELECT {_COLUMNS} FROM tasks{where} ORDER BY created_at,id", args)
    return [Task(*row) for row in rows]


def with_subagents(database: sqlite3.Connection, task_id: str) -> list[Task]:
    """The task and every task delegated under it, at any depth, oldest first."""
    rows = database.execute(
        "WITH RECURSIVE tree(id) AS (SELECT id FROM tasks WHERE id=? UNION SELECT tasks.id "
        f"FROM tasks JOIN tree ON tasks.parent_id=tree.id) SELECT {_COLUMNS} FROM tasks "
        "WHERE id IN tree ORDER BY created_at,id",
        (task_id,),
    )
    return [Task(*row) for row in rows]


def latest_top_level(database: sqlite3.Connection, session_id: str) -> Task | None:
    """The session's newest task that no other task delegated."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE session_id=? AND parent_id IS NULL "
        "ORDER BY rowid DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    return Task(*row) if row else None


def current(database: sqlite3.Connection, session_id: str) -> Task | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE session_id=? ORDER BY rowid DESC LIMIT 1",
        (session_id,),
    ).fetchone()
    return Task(*row) if row else None


def first(database: sqlite3.Connection, session_id: str) -> Task | None:
    """The session's first task, None before any began."""
    row = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE session_id=? ORDER BY rowid LIMIT 1", (session_id,)
    ).fetchone()
    return Task(*row) if row else None


def begin(
    database: sqlite3.Connection,
    *,
    session_id: str,
    message_id: int,
    instruction: str,
    trigger: str,
    toolset: str,
    owner: str,
    now: float,
    parent_id: str | None = None,
    delegation_key: str | None = None,
    subagent_type: str | None = None,
    description: str = "",
    readonly: bool = False,
) -> Task:
    task_id = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO tasks (id,session_id,message_id,instruction,trigger,toolset,parent_id,"
            "delegation_key,subagent_type,description,readonly,status,owner,epoch,lease_until,"
            "created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,'running',?,1,?,?,?)",
            (
                task_id,
                session_id,
                message_id,
                instruction,
                trigger,
                toolset,
                parent_id,
                delegation_key,
                subagent_type,
                description,
                readonly,
                owner,
                now + 60,
                now,
                now,
            ),
        )
    with transaction(database):
        database.execute("UPDATE messages SET task_id=? WHERE id=?", (task_id, message_id))
    task = find(database, task_id)
    assert task is not None
    return task


def posted(database: sqlite3.Connection, session_id: str, message_id: int, *, now: float) -> Task:
    """A finished task of Atlas's own holding what it said by itself in the chat `session_id`
    (`message_id`, a reply no rep message asked for), so its notification has a task to open:
    never run, recovered or counted as an answer (its trigger is `job`). It becomes the chat's
    current turn, so a chat whose turn is still open (`chat_turns.open_now`) is never posted in."""
    task_id = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO tasks (id,session_id,message_id,instruction,trigger,toolset,status,"
            "created_at,updated_at) VALUES (?,?,?,'','job','chat','completed',?,?)",
            (task_id, session_id, message_id, now, now),
        )
        database.execute("UPDATE messages SET task_id=? WHERE id=?", (task_id, message_id))
    task = find(database, task_id)
    assert task is not None
    return task


def written(
    database: sqlite3.Connection,
    session_id: str,
    message_id: int,
    *,
    instruction: str,
    trigger: str,
    toolset: str,
    result: str,
    now: float,
) -> Task:
    """A task already finished with `result`, which Atlas wrote without a model run: never run,
    recovered or counted as an answer, as `posted`."""
    task_id = uuid.uuid4().hex
    with transaction(database):
        database.execute(
            "INSERT INTO tasks (id,session_id,message_id,instruction,trigger,toolset,status,"
            "result,created_at,updated_at) VALUES (?,?,?,?,?,?,'completed',?,?,?)",
            (task_id, session_id, message_id, instruction, trigger, toolset, result, now, now),
        )
        database.execute("UPDATE messages SET task_id=? WHERE id=?", (task_id, message_id))
    task = find(database, task_id)
    assert task is not None
    return task


def claim(database: sqlite3.Connection, task_id: str, owner: str, *, now: float) -> Task | None:
    """Atomically claim eligible work with a fresh epoch; expired owners lose dispatch authority.

    Its helpers paused for an allowance with no card of their own carry on with it: the
    pause spared work held aside (`suspend_family`), and nothing but this work going on again
    tells them to. One that needs the computer again reserves a new window
    (`computer_costs.admit`)."""
    with transaction(database):
        changed = database.execute(
            "UPDATE tasks SET status='running',owner=?,epoch=epoch+1,lease_until=?,updated_at=? "
            "WHERE id=? AND stop_requested=0 AND (status='ready' OR "
            "(status='running' AND lease_until<=?))",
            (owner, now + 60, now, task_id, now),
        ).rowcount
        if changed:
            database.execute(
                "WITH RECURSIVE helpers(id) AS (SELECT id FROM tasks WHERE parent_id=? UNION ALL "
                "SELECT t.id FROM tasks t JOIN helpers h ON t.parent_id=h.id) "
                "UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,"
                "updated_at=? WHERE id IN (SELECT id FROM helpers) AND status='waiting' "
                "AND wait_reason IN (?,?) AND stop_requested=0 "
                "AND NOT EXISTS (SELECT 1 FROM stuck_cards s WHERE s.stuck_task_id=tasks.id)",
                (task_id, now, *sorted(waits.ALLOWANCES)),
            )
    return find(database, task_id) if changed else None


def owned(database: sqlite3.Connection, task: Task, *, now: float | None = None) -> bool:
    """Match owner/epoch and live state; supplying now also requires an unexpired lease."""
    found = find(database, task.id)
    return bool(
        found
        and found.owner == task.owner
        and found.epoch == task.epoch
        and (now is None or found.lease_until > now)
        and found.status == "running"
        and not found.stop_requested
    )


def heartbeat(
    database: sqlite3.Connection, owner: str, *, now: float, active_ids: frozenset[str]
) -> None:
    """Renew only tracked, unexpired executions; never resurrect a lost owner."""
    with transaction(database):
        database.executemany(
            "UPDATE tasks SET lease_until=? WHERE id=? AND owner=? AND status='running' "
            "AND lease_until>?",
            [(now + 60, task_id, owner, now) for task_id in active_ids],
        )


def finish(
    database: sqlite3.Connection,
    task: Task,
    status: TaskStatus,
    *,
    now: float,
    result: str = "",
    wait_reason: waits.Wait | None = None,
) -> bool:
    """End the run's execution of `task`, still its own (owner and epoch), as `status`; True when
    it did. Only unfinished work ends: work the user stopped meanwhile stays stopped, let go only
    by the stopped run's own end. Work an Atlas card owns never ends completed while a blocker
    holds it (waiting `blocked`, its card stuck) or it waits for a reconnect (`lost-access`,
    `lost_access.wait_for`); ending failed makes its card stuck (`stuck_cards`)."""
    from atlas.store import lost_access

    with transaction(database):
        ending = status == "completed" and task.parent_id is None
        blocked = None
        if ending and lost_access.waiting(database, task.id):
            status, wait_reason = "waiting", lost_access.HELD
        elif ending and (blocked := stuck_cards.blocker(database, task.id)) is not None:
            status, wait_reason = "waiting", "blocked"
        froms: list[TaskStatus] = [
            each
            for each in TASKS.sources(status)
            if each in TASKS.group("unfinished") or each == status == "stopped"
        ]
        ends = {"result": result, "wait_reason": wait_reason, "owner": None, "lease_until": 0}
        changed = TASKS.move(
            database,
            task.id,
            status,
            sources=froms,
            sets={**ends, "updated_at": now},
            where="owner=? AND epoch=?",
            args=(task.owner, task.epoch),
        )
        if changed and blocked is not None:
            if not stuck_cards.holds(database, task.id):
                stuck_cards.stuck(database, task.id, blocked, now=now)
            return changed
        if changed and status == "waiting":
            paused_on_the_rep(database, task.id, wait_reason, now)
        if changed and status == "completed":
            routine_memory.complete(database, task.id, result, now)
            if task.subagent_type == "watchVideo":
                from atlas.store import video_answers

                video_answers.answered(database, task.id, result)
            from atlas.store import next_checks

            next_checks.completed(database, task.id, now)
        elif changed and status == "failed" and _ended_failed(database, task, result, now):
            return changed
        record_notice(database, task.id, now)
    return changed


def paused_on_the_rep(
    database: sqlite3.Connection, task_id: str, wait: waits.Wait | None, now: float
) -> None:
    """Work an Atlas card owns, paused until the rep carries it on, makes the card stuck with Try
    again and the plain reason (`waits.PAUSED_ON_THE_REP`); a chat's pause is in that chat."""
    reason = waits.PAUSED_ON_THE_REP.get(wait) if wait else None
    if reason is not None and not stuck_cards.holds(database, task_id):
        stuck_cards.stuck(database, task_id, reason, now=now)


def fail(database: sqlite3.Connection, task_id: str, result: str, *, now: float) -> None:
    """End work no run owns any more as failed, as `finish` ends a run's: its card stuck, or a
    result saying it ended when nothing could carry it on (`stuck_cards.ended`). Work that already
    ended (the user's Stop among it) stays as it is."""
    with transaction(database):
        task = find(database, task_id)
        if task is None:
            return
        failed = {"stop_requested": 0, "result": result, "wait_reason": None, "owner": None}
        if not TASKS.move(
            database, task_id, "failed", sets={**failed, "lease_until": 0, "updated_at": now}
        ):
            return
        if not _ended_failed(database, task, result, now):
            record_notice(database, task_id, now)


def _ended_failed(database: sqlite3.Connection, task: Task, result: str, now: float) -> bool:
    """Failed work's Open item hears of it; True when its stuck card is the rep's notice."""
    from atlas.store import next_checks

    if task.toolset == "first_discovery":
        return True
    if next_checks.failed(database, task.id, now) and task.subagent_type != "openItemCheck":
        # A Next check that tries again by itself, like a routine's run that runs again, shown
        # only once its failure repeats; a check routine's run of the release before still
        # reports to the Coordinator below.
        next_checks.failed_again(database, task.id, result, now)
        return True
    return task.parent_id is None and _failed_stuck(database, task.id, result, now)


def _failed_stuck(database: sqlite3.Connection, task_id: str, result: str, now: float) -> bool:
    """The stuck card is the user's one notice of failed work; a brief's failure is its own, and a
    routine's run that failed with its routine running again by itself has none, but a failure
    before the model answered that repeats (`routines.fails_quietly`)."""
    from atlas.store import github_events, routines

    brief = database.execute(
        "SELECT 1 FROM execution_cards WHERE task_id=? AND routine_id LIKE 'brief:%'", (task_id,)
    ).fetchone()
    card = execution_cards.owning_card(database, task_id, discussions=False)
    if card is not None and not brief and not stuck_cards.carries_on(database, card):
        # Nothing the rep could press would carry it on: it reaches them as a result.
        stuck_cards.ended(database, card, result, now)
        return True
    if stuck_cards.holds(database, task_id):
        return True
    if brief:
        return False
    reason = f"Atlas couldn't finish this: {result}" if result else "Atlas couldn't finish this."
    if card is not None and github_events.closing_run(database, task_id):
        # A babysat pull request closed: no later run tells the user (`github_events.ended_by`).
        return stuck_cards.stuck(database, task_id, reason, now=now)
    if card is not None and routines.fails_quietly(database, task_id, now):
        # Nothing to do and nothing to decide: its routine's next run reads it and acts.
        return True
    task = find(database, task_id)
    if task is not None and task.subagent_type in {"routineRun", "openItemCheck"}:
        # A routine's repeated failure goes to the Coordinator, which shows the routine as stuck
        # on Routines with Try again, or lets it go; Atlas's own failed check keeps its stuck
        # card, held until the Coordinator raises it
        # (docs/adr/2026-10-31-background-work-reports-to-a-coordinator.md).
        from atlas.store import coordinator_reports, routine_stuck

        coordinator_reports.failed(
            database, task_id, routine_stuck.Stuck(reason, "try_again", None), now
        )
        if task.subagent_type == "routineRun":
            return True
    return stuck_cards.stuck(database, task_id, reason, now=now)


def queue_revocation(database: sqlite3.Connection, task_id: str) -> None:
    database.execute(
        "INSERT OR IGNORE INTO task_revocations SELECT id,epoch,session_id,trigger FROM "
        "tasks WHERE id=?",
        (task_id,),
    )


def stop(
    database: sqlite3.Connection,
    task_id: str,
    *,
    now: float,
    cancel_routines: bool = True,
    keep_open_items: bool = False,
    keeping_hand_overs: bool = False,
) -> list[str]:
    """Stop the task and its helpers, returning the ids stopped; with `cancel_routines`, the
    routines they scheduled too, except, with `keep_open_items`, those serving an Open item
    (`stop_derived`). With `keeping_hand_overs` (the user's own Stop, a StopSubagent), a helper
    under the task waiting on the user's Hand back is left waiting, and so is every task above it
    here, whose running turn its caller's control cuts short: only the user's press ends a
    hand-over (`held_hand_overs`). A stop of that helper itself ends it, and every stop of Atlas's
    own (a withdrawn card, retired work, deleted work) ends them all."""
    from atlas.store import background_commands, coding_jobs, held_hand_overs, subagent_reports

    with transaction(database):
        tree = database.execute(
            "WITH RECURSIVE children(id,parent_id,status,wait_reason) AS (SELECT id,parent_id,"
            "status,wait_reason FROM tasks WHERE id=? UNION ALL SELECT tasks.id,tasks.parent_id,"
            "tasks.status,tasks.wait_reason FROM tasks JOIN children "
            "ON tasks.parent_id=children.id) SELECT id,parent_id,status,wait_reason FROM children",
            (task_id,),
        ).fetchall()
        kept = held_hand_overs.holding(task_id, tree) if keeping_hand_overs else set[str]()
        ids = [row[0] for row in tree if row[0] not in kept]
        background_commands.drop(database, ids)
        coding_jobs.drop(database, ids, now=now)
        for each in ids:
            queue_revocation(database, each)
            database.execute(
                "UPDATE execution_cards SET deliver_at=NULL WHERE task_id=? AND visible=0", (each,)
            )
        # A chat turn that answered ends completed while a card it left is still being sent (a
        # text waiting on the Mac): stopping it stops that send too.
        database.executemany(
            "UPDATE tasks SET stop_requested=1,status='stopped',wait_reason=NULL,"
            "updated_at=?,paused_by_routine=NULL WHERE id=? "
            f"AND (status NOT IN {TASKS.sql('ran_to_an_end')} OR status='completed' AND "
            f"{proposed_by('tasks.id', ('sending',))})",
            [(now, each) for each in ids],
        )
        subagent_reports.mark_reported(database, held_hand_overs.ended_under(tree, kept))
        if cancel_routines:
            from atlas.store import routine_automation

            ids.extend(
                routine_automation.stop_derived(database, ids, now, keep_open_items=keep_open_items)
            )
            if not keep_open_items:
                from atlas.store import next_checks

                next_checks.stopped_with(database, ids, now)
    return ids


def fenced_because(database: sqlite3.Connection, task_id: str) -> str | None:
    """Why the work was fenced, when it was."""
    row = database.execute("SELECT why FROM task_fences WHERE task_id = ?", (task_id,)).fetchone()
    return str(row[0]) if row else None


def fence(
    database: sqlite3.Connection,
    task_id: str,
    *,
    why: str,
    now: float,
    reason: str | None = stuck_cards.FENCED,
) -> list[str]:
    """Stop admitted event work and its helpers once what admitted it no longer holds (its
    source, binding, grant or owning definition changed). Work fenced only because its connection
    needs reconnecting is held for the rep to connect it instead (`lost_access`), stopping nothing.
    Otherwise a card already in front of the rep is stuck for `reason`, so it never just shows
    "stopped"; None when nothing was given up (a newer version of the item carries on, or the rep
    changed the routine). Work nobody has seen yet leaves no trace for the user; for Admins every
    fence keeps `why` (`fenced_because`). Routines the work created keep their schedule: a changed
    source is not the rep's Stop. Returns the stopped Task ids."""
    from atlas.store import lost_access

    if lost_access.hold(database, task_id, now):
        return []
    with transaction(database):
        shown = reason is not None and stuck_cards.shown(database, task_id)
        stopped = stop(database, task_id, now=now, cancel_routines=False)
        database.execute(
            "INSERT OR REPLACE INTO task_fences (task_id, why, fenced_at) VALUES (?, ?, ?)",
            (task_id, why, now),
        )
        if shown and reason is not None:
            stuck_cards.stuck(database, task_id, reason, now=now)
    return stopped


def continue_task(database: sqlite3.Connection, task_id: str, *, now: float) -> bool:
    """Explicit continuation resets retry/stall eligibility, the Check-in count, the last notice
    (so the next wait is told again) and a resumed routine's quiet choice; work that waited on
    the user's answer has its blocked plan items carried on (`task_todos.carry_on_answered`),
    however the answer came. False, changing nothing, for work that ended: its routine was
    stopped or passed its deadline."""
    from atlas.store import lost_access, task_todos

    card = execution_cards.owning_card(database, task_id, discussions=False)
    if card is not None and not stuck_cards.carries_on(database, card):
        return False
    before = find(database, task_id)
    with transaction(database):
        database.execute("DELETE FROM compaction_attempts WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_checkpoint_attempts WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_progress WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_retries WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM task_resumes WHERE task_id=?", (task_id,))
        database.execute("DELETE FROM routine_retries WHERE task_id=?", (task_id,))
        lost_access.forget(database, task_id)
        changed = database.execute(
            "UPDATE tasks SET status='ready',stop_requested=0,wait_reason=NULL,owner=NULL,"
            "lease_until=0,iterations=0,calls_since_direction=0,last_notice=NULL,updated_at=? "
            f"WHERE id=? AND status IN {TASKS.sql('stalled')}",
            (now, task_id),
        ).rowcount
        if changed:
            database.execute("UPDATE routine_progress SET quiet=0 WHERE task_id=?", (task_id,))
            stuck_cards.clear(database, [task_id])
            if before is not None and before.wait_reason == waits.ANSWER:
                task_todos.carry_on_answered(database, task_id, now=now)
        return bool(changed)


_POLLING_COMMANDS = (
    "status='waiting' AND wait_reason='command' AND stop_requested=0 AND superseded=0"
)


def wake_commands(database: sqlite3.Connection, *, now: float) -> None:
    """Wake managed command polling without clearing Stop or retry/stall evidence."""
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,updated_at=?"
            f" WHERE {_POLLING_COMMANDS}",
            (now,),
        )


def polling_commands(database: sqlite3.Connection) -> list[str]:
    """The tasks polling a managed command, which the next `wake_commands` wakes."""
    return [row[0] for row in database.execute(f"SELECT id FROM tasks WHERE {_POLLING_COMMANDS}")]


def wake_waiting(
    database: sqlite3.Connection, task_ids: list[str], reason: str, *, now: float
) -> None:
    """Ready each of `task_ids` still waiting for `reason` (and not stopped) to carry on."""
    with transaction(database):
        database.executemany(
            "UPDATE tasks SET status='ready',wait_reason=NULL,owner=NULL,lease_until=0,"
            "updated_at=?,queue_order=(SELECT COALESCE(MAX(queue_order),0)+1 FROM tasks)"
            " WHERE id=? AND status='waiting' AND wait_reason=? AND stop_requested=0"
            " AND superseded=0",
            [(now, task_id, reason) for task_id in task_ids],
        )


def release_owner(database: sqlite3.Connection, owner: str, *, now: float) -> None:
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0,updated_at=? "
            "WHERE owner=? AND status='running' AND stop_requested=0",
            (now, owner),
        )


def requeue(database: sqlite3.Connection, task: Task, *, now: float) -> None:
    """Give a running execution's task back ready and unowned, unless another execution took it
    or the user stopped it meanwhile; the next claim starts a new epoch."""
    with transaction(database):
        database.execute(
            "UPDATE tasks SET status='ready',owner=NULL,lease_until=0,updated_at=? "
            "WHERE id=? AND owner=? AND epoch=? AND status='running' AND stop_requested=0",
            (now, task.id, task.owner, task.epoch),
        )


def ready(database: sqlite3.Connection, *, now: float) -> list[Task]:
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE stop_requested=0 AND "
        "(status='ready' OR (status='running' AND lease_until<=?)) "
        "ORDER BY CASE WHEN created_at<? OR trigger IN ('chat','compose') "
        "THEN 0 ELSE 1 END,queue_order,created_at,rowid",
        (now, now - 300),
    )
    return [Task(*row) for row in rows]


def start_step(
    database: sqlite3.Connection, task: Task, call_id: str, name: str, arguments: str
) -> bool:
    with transaction(database):
        if not owned(database, task):
            return False
        return bool(
            database.execute(
                "INSERT OR IGNORE INTO task_steps VALUES (?,?,?,?,'started',NULL)",
                (task.id, call_id, name, arguments),
            ).rowcount
        )


def complete_step(database: sqlite3.Connection, task: Task, call_id: str, output: str) -> None:
    with transaction(database):
        if owned(database, task):
            database.execute(
                "UPDATE task_steps SET status='completed',output=? WHERE task_id=? AND call_id=?",
                (output, task.id, call_id),
            )


def uncertain_steps(database: sqlite3.Connection, task: Task) -> bool:
    with transaction(database):
        changed = database.execute(
            "UPDATE task_steps SET status='uncertain' WHERE task_id=? AND status='started'",
            (task.id,),
        ).rowcount
    return bool(changed)


def read_skill(database: sqlite3.Connection, task_id: str, name: str) -> bool:
    """Whether the task's run loaded the skill `name` with Skill (under its name now or an old
    one, `atlas.tool_names`), by any of its ids."""
    loads = ("Skill", *old_names("Skill"))
    for (output,) in database.execute(
        "SELECT output FROM task_steps WHERE task_id=? AND name IN"
        f" ({','.join('?' * len(loads))}) AND status='completed'",
        (task_id, *loads),
    ):
        try:
            loaded: object = json.loads(output or "")
        except ValueError:
            continue
        if isinstance(loaded, dict):
            fields = cast(dict[str, object], loaded)
            if fields.get("name") == name and "error" not in fields:
                return True
    return False


def children(database: sqlite3.Connection, task_id: str) -> list[Task]:
    rows = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE parent_id=? ORDER BY created_at,id", (task_id,)
    )
    return [Task(*row) for row in rows]


def delegated(database: sqlite3.Connection, key: str) -> Task | None:
    row = database.execute(
        f"SELECT {_COLUMNS} FROM tasks WHERE delegation_key=?", (key,)
    ).fetchone()
    return Task(*row) if row else None


def terminal(task: Task) -> bool:
    return task.status in TASKS.group("finished")


def correct(
    database: sqlite3.Connection, task_id: str, text: str, *, now: float, batch: int
) -> None:
    """Continue a Subagent with a corrected instruction as part of the parent's current batch,
    so its new result is reported on its own."""
    with transaction(database):
        queue_revocation(database, task_id)
        database.execute(
            "UPDATE tasks SET instruction=?,status='ready',result='',owner=NULL,"
            "epoch=epoch+1,lease_until=0,wait_reason=NULL,batch=?,reported=0,"
            "calls_since_direction=0,updated_at=? WHERE id=? AND stop_requested=0",
            (text, batch, now, task_id),
        )


def same_execution(database: sqlite3.Connection, task: Task) -> bool:
    found = find(database, task.id)
    return bool(found and found.owner == task.owner and found.epoch == task.epoch)


def advance_iteration(database: sqlite3.Connection, task: Task) -> None:
    with transaction(database):
        if same_execution(database, task):
            database.execute(
                "UPDATE tasks SET iterations=iterations+1,"
                "calls_since_direction=calls_since_direction+1 WHERE id=?",
                (task.id,),
            )


def pause(database: sqlite3.Connection, task: Task, reason: waits.Wait) -> None:
    with transaction(database):
        if same_execution(database, task):
            database.execute("UPDATE tasks SET wait_reason=? WHERE id=?", (reason, task.id))


def stall(database: sqlite3.Connection, task: Task, notice: str) -> None:
    """Pause the task as stalled, its result the notice the rep reads."""
    with transaction(database):
        if same_execution(database, task):
            database.execute(
                "UPDATE tasks SET wait_reason='stalled',result=? WHERE id=?", (notice, task.id)
            )


# The waits that hold work aside rather than queue it (`waits.SET_ASIDE`).
_ASIDE_WAITS = sorted(waits.SET_ASIDE)
_ASIDE = ",".join("?" * len(_ASIDE_WAITS))


def queued_count(database: sqlite3.Connection) -> int:
    """Unfinished work counted against the queue limit. Work waiting aside never counts, so it
    never blocks rounds, routines or briefs: a wait on the user or on what only they or the outside
    world end (`_ASIDE_WAITS`), a routine's run held behind an earlier run of it that waits so (or
    its routine paused or stopped, `routine_states.run_fence`), and event work not yet started while
    proactivity is off."""
    return database.execute(
        f"SELECT COUNT(*) FROM tasks t WHERE status IN {TASKS.sql('unfinished')} "
        f"AND superseded=0 AND NOT (status='waiting' AND wait_reason IN ({_ASIDE})) "
        "AND NOT (? AND status='ready' AND EXISTS("
        "SELECT 1 FROM proactive_observations o WHERE o.task_id=t.id)) "
        f"AND NOT (status='ready' AND {routine_states.run_fence_sql('t.id')} IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM briefs b WHERE b.task_id=t.id "
        "AND t.trigger<>'event')) "
        "AND NOT (status='ready' AND NOT EXISTS (SELECT 1 FROM briefs b WHERE b.task_id=t.id) "
        "AND EXISTS (SELECT 1 FROM routine_runs own JOIN routine_runs previous "
        "ON previous.routine_id=own.routine_id AND previous.rowid<own.rowid "
        "JOIN tasks p ON p.id=previous.task_id WHERE own.task_id=t.id "
        f"AND p.status='waiting' AND p.wait_reason IN ({_ASIDE})))",
        (*_ASIDE_WAITS, not config.proactivity_settings().enabled, *_ASIDE_WAITS),
    ).fetchone()[0]


def steps(
    database: sqlite3.Connection, task_id: str, *, whole: bool = False
) -> list[dict[str, str]]:
    """`task_id`'s steps, oldest first, each with its result's words cut to 200 characters; with
    `whole`, uncut (up to 4,000), for a reader that filters them before cutting them itself."""
    rows = database.execute(
        "SELECT call_id,name,arguments,status,output FROM task_steps WHERE task_id=? "
        "ORDER BY rowid",
        (task_id,),
    )
    found: list[dict[str, str]] = []
    for call_id, name, arguments, status, output in rows:
        result: dict[str, Any] = json.loads(output) if output else {}
        said = str(result.get("message", result.get("error", result.get("output", ""))))
        summary = said[:4000] if whole else said[:200]
        found.append(
            {
                "call_id": call_id,
                "name": name,
                "arguments": arguments,
                "status": status,
                "summary": summary,
            }
        )
    return found


def family_sessions(database: sqlite3.Connection, task: Task) -> list[str]:
    """The sessions of every task in the trees rooted in `task`'s root session (each task begun
    there, its Subagents and theirs), the root session first."""
    home = root(database, task).session_id
    found: list[str] = []
    waiting = list_tasks(database, home)
    while waiting:
        member = waiting.pop(0)
        if member.session_id not in found:
            found.append(member.session_id)
        waiting.extend(children(database, member.id))
    return found


def browser_owner(database: sqlite3.Connection, task: Task) -> Task:
    """The task whose cloud browser and Screen `task` uses, as it stands now: a computerUse
    Subagent drives its parent's, as Grok Bot's computerUse drives the bot's own desktop
    (docs/adr/2026-10-30-computeruse-drives-its-parents-browser.md); any other task, its own."""
    if task.subagent_type == "computerUse" and task.parent_id:
        parent = find(database, task.parent_id)
        if parent is not None:
            return parent
    return task


def root(database: sqlite3.Connection, task: Task) -> Task:
    while task.parent_id:
        parent = find(database, task.parent_id)
        assert parent is not None
        task = parent
    return task


def resource_wait(database: sqlite3.Connection, session_id: str, waiting: bool) -> None:
    """Record a live capacity wait without relinquishing execution ownership or calling a model."""
    with transaction(database):
        database.execute(
            "UPDATE tasks SET wait_reason=? WHERE session_id=? AND status='running' "
            "AND (wait_reason IS NULL OR wait_reason='capacity')",
            ("capacity" if waiting else None, session_id),
        )
