"""Save goal-bounded routines under the creating execution's verified request scope."""

import hashlib
import json
import sqlite3

from atlas.api import routines as rpc_routines
from atlas.api.contracts.routines import OnceTrigger, RoutineScheduleParams, RoutineView
from atlas.api.routine_triggers import from_written
from atlas.api.routines import Connection
from atlas.proactive.schedules import clock_zone, next_run
from atlas.store import (
    execution_cards,
    open_item_routines,
    routine_automation,
    routines,
    task_directions,
    tasks,
)
from atlas.store.db import transaction
from atlas.tools.registry import JsonObject, ToolContext
from atlas.tools.untrusted import carries_a_secret


def schedule(
    connection: Connection,
    args: JsonObject,
    context: ToolContext,
    *,
    timing: routines.Timing | None = None,
) -> RoutineView:
    """Save or reuse future work under verified ownership and scope, a new routine at `timing`;
    ValueError or RpcError saying why not. One the user allowed on its card (`reviewed_card_id`)
    is saved after its run ended, under the card's own checks."""
    task = context.task
    now = context.clock().timestamp()
    if task is None or (
        context.reviewed_card_id is None and not tasks.owned(context.database, task, now=now)
    ):
        raise ValueError("This task no longer owns its execution.")
    named = args.get("open_item_id")
    if named is not None and not isinstance(named, str):
        raise ValueError("Give open_item_id as the Open item's id.")
    args = {name: value for name, value in args.items() if name != "open_item_id"}
    if str(args.get("subject", "")).startswith("open_item:"):
        raise ValueError(
            "Open items already owns this outcome check; edit its entry "
            "to adjust continuation instead of creating a duplicate routine."
        )
    params = _parameters(args)
    _event_scope(params)
    root = tasks.root(context.database, task)
    card = execution_cards.find(context.database, root.id)
    inherit(connection.database, params, root, card)
    _check_timing(params, now)
    if params.id:
        raise ValueError("Use the saved routine controls to edit an existing routine.")
    key = task.id + ":" + context.tool_call_id
    with transaction(context.database):
        if context.authority_guard:
            context.authority_guard()
        if previous := routine_automation.dispatched(context.database, key):
            return _view(context, previous, now)
        item_id = open_item_routines.tied_item(context.database, task, named)
        origin = routine_automation.Origin(
            task.id,
            root.id,
            _source_routine(context, root, card),
            "\n".join(task_directions.rep_instructions(context.database, root))[:6000],
            task.trigger,
            now,
        )
        scope, match = _identity(params, context, root, task)
        if matched := routine_automation.matching(context.database, match):
            _reuse(connection, params, matched, origin, key, scope)
            routine_id = matched
        else:
            routine_id = rpc_routines.save_definition(connection, params, timing=timing).routine.id
            routine_automation.save(
                context.database, routine_id, _automation(params, root), scope, match, origin, key
            )
            _seed(connection, routine_id, task)
        routines.ask_in(context.database, routine_id, root.session_id)
        if item_id:
            open_item_routines.tie(context.database, item_id, routine_id, now)
        return _view(context, routine_id, now)


def _automation(params: RoutineScheduleParams, root: tasks.Task) -> routine_automation.Automation:
    return routine_automation.Automation(
        params.subject,
        params.reason,
        root.instruction,
        params.explicit_timing,
        params.completion_condition,
        params.unbounded,
        "active",
    )


def _reuse(
    connection: Connection,
    params: RoutineScheduleParams,
    routine_id: str,
    origin: routine_automation.Origin,
    key: str,
    scope: str,
) -> None:
    """The routine already carrying this goal on the same trigger, which this work joins; refused
    when its goal was stopped or changed since."""
    from atlas.api.routine_readiness import check

    database = connection.database
    current = routine_automation.find(database, routine_id)
    existing = routines.find(database, routine_id)
    if current is None or current.state != "active" or existing is None or existing.deleted:
        raise ValueError("This goal was stopped or changed; use saved controls with new direction.")
    check(connection, params)
    routine_automation.add_origin(database, routine_id, origin, key)
    routine_automation.merge_limits(database, routine_id, scope)


def _view(context: ToolContext, routine_id: str, now: float) -> RoutineView:
    routine = routines.find(context.database, routine_id)
    assert routine is not None
    return rpc_routines.view(context.database, routine, now=now)


def _identity(
    params: RoutineScheduleParams, context: ToolContext, root: tasks.Task, task: tasks.Task
) -> tuple[str, str]:
    scope = json.dumps(
        {
            # The routine's Projects, now dropped; kept so stored scopes and identities match.
            "projects": [],
            "authority_limits": [
                *task_directions.rep_instructions(context.database, root),
                *([task.instruction] if task.parent_id else []),
            ],
        },
        sort_keys=True,
    )
    if len(scope) > 24000 or carries_a_secret(scope):
        raise ValueError("Simplify this goal's scope and keep credentials out of saved routines.")
    identity: list[object] = [
        params.subject,
        params.instruction,
        params.trigger.model_dump(),
        params.ends_at,
        [],
        params.explicit_timing,
        params.completion_condition,
        params.unbounded,
    ]
    return scope, hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


# The flat fields `UpdateRoutine`'s are read as for a trigger (`routine_triggers.from_written`).
_TRIGGER_FIELDS = frozenset(
    {"schedule", "at", "timezone", "event", "watches", "watch_pages", "research_poll_seconds"}
)


def _parameters(args: JsonObject) -> RoutineScheduleParams:
    """The routine a goal's `UpdateRoutine` create asked for: its trigger from the flat fields, and
    what ends its goal written into its instruction, where each run reads it."""
    written = rpc_routines.at_its_moment(args)
    trigger = from_written(written)
    if trigger is None:
        raise ValueError("Choose a future check time.")
    condition = str(written.get("completion_condition") or "").strip()
    instruction = str(written.get("instruction") or "")
    if condition and "Finished when:" not in instruction:
        instruction += "\nFinished when: " + condition
    params = RoutineScheduleParams.model_validate(
        {
            **{key: value for key, value in written.items() if key not in _TRIGGER_FIELDS},
            "instruction": instruction,
            "trigger": trigger,
        }
    )
    if params.enabled is False:
        raise ValueError("Automatic scheduling saves future work; use saved controls to pause it.")
    if carries_a_secret(params.model_dump_json()):
        raise ValueError("Keep credentials and private signed URLs out of routine definitions.")
    return params


def _source_routine(
    context: ToolContext,
    root: tasks.Task,
    card: execution_cards.Card | None,
) -> str | None:
    requested = (
        root.trigger != "event"
        and context.database.execute(
            "SELECT 1 FROM briefs WHERE task_id=?",
            (root.id,),
        ).fetchone()
    )
    return card.routine_id if card and not requested else None


def inherit(
    database: sqlite3.Connection,
    params: RoutineScheduleParams,
    root: tasks.Task,
    card: execution_cards.Card | None,
) -> None:
    if card is None or card.routine_id is None:
        return
    built_in = (
        card.definition_json == "{}"
        and database.execute("SELECT 1 FROM briefs WHERE task_id=?", (root.id,)).fetchone()
    )
    current = routines.find(database, card.routine_id)
    if (
        current is None
        or current.deleted
        or not built_in
        and routines.memory_scope(database, current) != card.memory_scope
    ):
        raise ValueError(
            "The originating goal changed; this occurrence cannot create new standing work."
        )
    if (
        current.revision
        != json.loads(card.definition_json).get("expected_revision", current.revision)
        and not current.enabled
    ):
        raise ValueError("The originating routine was disabled.")
    state = routine_automation.find(database, card.routine_id)
    if state and state.state != "active":
        raise ValueError("The originating goal is no longer active.")
    if current.ends_at is not None:
        if params.ends_at is not None and params.ends_at > current.ends_at:
            raise ValueError("A derived check cannot extend the originating deadline.")
        params.ends_at = current.ends_at
        params.unbounded = False


def _seed(connection: Connection, routine_id: str, task: tasks.Task) -> None:
    rows = connection.database.execute(
        "SELECT content FROM messages WHERE task_id=? AND role IN ('assistant','tool') "
        "ORDER BY id DESC LIMIT 16",
        (task.id,),
    ).fetchall()
    evidence = "\n".join(
        row[0][:2000] for row in reversed(rows) if row[0] and not carries_a_secret(row[0])
    )[-12000:]
    if evidence:
        connection.database.execute(
            "UPDATE routine_memory SET previous_result=? WHERE routine_id=?", (evidence, routine_id)
        )


def _event_scope(params: RoutineScheduleParams) -> None:
    trigger = params.trigger
    if trigger.kind != "event":
        return
    if not params.completion_condition and not params.ends_at and not params.unbounded:
        raise ValueError("A continuing event goal needs a finish condition or monitoring horizon.")
    if not trigger.resource:
        raise ValueError("Goal event continuation needs an exact source resource.")


def _check_timing(params: RoutineScheduleParams, now: float) -> None:
    trigger = params.trigger
    if (
        trigger.kind == "schedule"
        and not params.explicit_timing
        and not (params.ends_at or params.completion_condition or params.unbounded)
    ):
        params.trigger = OnceTrigger(
            kind="once",
            at=next_run(trigger.cron, clock_zone(trigger.timezone), now),
            timezone=trigger.timezone,
        )
    rpc_routines.scheduled_time(params, now)
