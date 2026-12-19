"""`UpdateRoutine`: the user's routines created, read and changed from chat and runs.

See docs/adr/2026-10-29-routines-save-without-a-yes.md."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas.api import (
    one_watch,
    reminder_items,
    routine_actions,
    routine_scheduling,
    teammate_routines,
)
from atlas.api import routines as rpc_routines
from atlas.api.contracts.routines import (
    RoutineActionParams,
    RoutineSaveParams,
    RoutineTrigger,
    RoutineView,
)
from atlas.api.routine_edits import finished_when
from atlas.api.routine_event_coverage import drive_file_heard
from atlas.api.routine_triggers import TRIGGER, from_written, updated_trigger
from atlas.api.routines import RunConnection
from atlas.api.rpc_errors import RpcError
from atlas.connections import coding_job_github
from atlas.connections.reach import Using
from atlas.harness.rep_time import on_rep_clock
from atlas.harness.routine_reading import BUILT_IN_SOURCES
from atlas.integrations.errors import ProviderError
from atlas.proactive.schedules import clock_zone, cron_of, one_off_at
from atlas.store import (
    connections,
    execution_cards,
    observations,
    routine_automation,
    routine_cards,
    routines,
    tasks,
)
from atlas.store.db import transaction
from atlas.store.routines import RUNS_APART_SECONDS
from atlas.tools import action_review
from atlas.tools.registry import JsonObject, ToolContext, tool_error
from atlas.tools.routines import TRIGGER_TYPES, UPDATE_ROUTINE, WRITING_ROUTINES
from atlas.tools.untrusted import carries_a_secret


class RoutineAction(StrEnum):
    """What `UpdateRoutine` does, its `action`."""

    CREATE = "create"
    GET = "get"
    UPDATE = "update"
    PAUSE = "pause"
    RESUME = "resume"
    MUTE = "mute"
    UNMUTE = "unmute"
    DELETE = "delete"
    RUN = "run"


_SAVED = (
    "Saved; no yes needed. Confirm it in a sentence or two of your own: what it does, the saved "
    "time from this result (its schedule or one-off time, its timing and next run) and where its "
    "results go. Don't tell the user how to change, pause or delete it."
)
_DONE = {
    RoutineAction.CREATE: _SAVED,
    RoutineAction.UPDATE: _SAVED,
    RoutineAction.PAUSE: "Paused; it runs again once resumed.",
    RoutineAction.RESUME: "Switched back on.",
    RoutineAction.MUTE: (
        "Muted; it keeps running and recording history without surfacing normal Home cards. "
        "Errors and approvals still alert the user."
    ),
    RoutineAction.UNMUTE: "Unmuted; normal Home delivery is back on.",
    RoutineAction.DELETE: (
        "Deleted: the Routines page has no way to bring it back. If the user wants it again, set "
        "it up again. Don't say they can get it back or that it's still on Routines."
    ),
    RoutineAction.RUN: "A run of it started now; its result comes the way its results always do.",
}
_MORNING_BRIEF_DELETED = (
    "Deleted: the Morning brief is off. The Morning brief switch on the Routines page brings it "
    "back."
)
_WRITTEN = frozenset({RoutineAction.CREATE, RoutineAction.UPDATE})
_SWITCHES_AND_EDITS = frozenset(
    {
        RoutineAction.UPDATE,
        RoutineAction.PAUSE,
        RoutineAction.RESUME,
        RoutineAction.MUTE,
        RoutineAction.UNMUTE,
        RoutineAction.DELETE,
    }
)
_ENDING = frozenset({RoutineAction.PAUSE, RoutineAction.DELETE})
_HELD_ACTIONS = frozenset(
    {
        RoutineAction.CREATE,
        RoutineAction.UPDATE,
        RoutineAction.PAUSE,
        RoutineAction.RESUME,
        RoutineAction.MUTE,
        RoutineAction.UNMUTE,
        RoutineAction.DELETE,
    }
)
_TRIGGER_FIELDS = (
    "schedule",
    "at",
    "timezone",
    "event",
    "github",
    "watches",
    "research_poll_seconds",
    "check_script",
)
_GITHUB_FIELDS = {"userAllowlist": "user_allowlist", "ciBranch": "ci_branch"}
_TIMING_FIELDS = ("timing", "earlyMinutes", "lateMinutes")
_ARGUMENTS = frozenset(
    {
        "action",
        "id",
        "name",
        "prompt",
        "description",
        "schedule",
        "trigger",
        "at",
        "research_poll_seconds",
        "check_script",
        "enabled",
        "ends_at",
        "stop_reason",
        "stop_note",
        "goal",
        "open_item_id",
        "next_run",
        *_TIMING_FIELDS,
    }
)
_HELD = (
    "Someone else's message started this run, so this routine change waits for the user's Allow "
    "once or Deny on its card; nothing changed yet. Don't ask again in other words."
)
_NOT_STARTED = {
    "running": "Its last run is still at work; its result comes when that run finishes.",
    "off": "It is paused or has ended; resume it first, or change its trigger.",
    "saturated": "Atlas's queue is full just now; say so and try again in a few minutes.",
}
_RECENT_RUNS = 5
_RUN_RESULT_CHARS = 600

_Handler = Callable[[RunConnection, JsonObject, ToolContext], Awaitable[RoutineView]]


async def invoke(connection: RunConnection, args: JsonObject, context: ToolContext) -> str:
    """Carry out one action of `UpdateRoutine`; a refusal comes back as a tool error saying what
    to do instead."""
    try:
        action = RoutineAction(args.get("action"))
    except ValueError:
        return tool_error("Choose create, get, update, pause, resume, mute, unmute, delete or run.")
    if unknown := sorted(set(args) - _ARGUMENTS):
        return tool_error(f"{UPDATE_ROUTINE} takes no " + ", ".join(unknown) + ".")
    try:
        written = _written(action, args)
    except ValueError as error:
        return tool_error(str(error))
    if refused := _refused(action, written, context):
        return tool_error(refused)
    try:
        if action is RoutineAction.GET:
            return _get(connection, written.get("id"))
        if action in _HELD_ACTIONS and _woken_by_someone_else(context):
            return _held(connection, action, args, written, context)
        ending = _existing(connection, written.get("id")) if action in _ENDING else None
        view = await _HANDLERS[action](connection, written, context)
    except (ValueError, ZoneInfoNotFoundError, RpcError) as error:
        return tool_error(str(error))
    counting = await _counting_on(connection, ending, action)
    with transaction(context.database):
        if action is RoutineAction.CREATE:
            teammate_routines.bind_from_tool(
                context.database, view.id, context.session_id, has_goal=bool(written.get("goal"))
            )
            view = _view(connection, view.id)
        routine_cards.shown(
            context.database, context.session_id, view.id, context.clock().timestamp()
        )
    if action is RoutineAction.CREATE and view.teammate_id is not None:
        teammate_routines.notify_routine_changed(
            connection, context.database, view.id, teammate_ids=(view.teammate_id,)
        )
    done = (
        _MORNING_BRIEF_DELETED
        if action is RoutineAction.DELETE and view.id == "brief:morning"
        else _DONE[action]
    )
    return json.dumps(
        {
            "routine": _described(connection, view),
            **counting,
            "message": done + counting.get("message", ""),
        }
    )


async def _counting_on(
    connection: RunConnection, ending: routines.Routine | None, action: RoutineAction
) -> JsonObject:
    pattern = reminder_items.mentions(ending) if ending else None
    if pattern is None:
        return {}
    items = reminder_items.items_mentioning(connection.database, pattern)
    pages = await asyncio.to_thread(reminder_items.pages_mentioning, pattern)
    if not items and not pages:
        return {}
    deleted = action is RoutineAction.DELETE
    return {
        "message": reminder_items.DELETED if deleted else reminder_items.PAUSED,
        "open_items": [
            {"id": item.id, "heading": item.text, "lines": lines} for item, lines in items
        ],
        "rolodex_pages": [
            {"path": page.path, "name": page.name, "lines": lines} for page, lines in pages
        ],
    }


def _written(action: RoutineAction, args: JsonObject) -> JsonObject:
    written = {key: value for key, value in args.items() if key not in {"prompt", "trigger"}}
    if "prompt" in args:
        written["instruction"] = args["prompt"]
    if isinstance(args.get("schedule"), str):
        written["schedule"] = cron_of(str(args["schedule"]))
    if isinstance(args.get("trigger"), dict):
        trigger = dict(cast(dict[str, Any], args["trigger"]))
        kind = trigger.pop("type", "event" if "source" in trigger else None)
        if kind not in TRIGGER_TYPES:
            raise ValueError("Give the trigger a type: " + ", ".join(TRIGGER_TYPES) + ".")
        if kind == "event":
            written["event"] = trigger
        elif kind == "github":
            written["github"] = {
                _GITHUB_FIELDS.get(key, key): value for key, value in trigger.items()
            }
        else:
            written["watches"] = [{**trigger, "kind": kind}]
            if action is RoutineAction.CREATE and not written.get("schedule"):
                raise ValueError(
                    f"A {kind} trigger is watched on a schedule: give the schedule that says how "
                    "often to look."
                )
    if action is RoutineAction.UPDATE and "enabled" in written:
        raise ValueError("On update, leave enabled out and use pause or resume.")
    for minutes in ("earlyMinutes", "lateMinutes"):
        value = written.get(minutes)
        if value is not None and (not isinstance(value, int) or value < 0):
            raise ValueError(f"Give {minutes} as a whole number of minutes, 0 or more.")
    if written.get("timing") not in {None, "exact", "flexible"}:
        raise ValueError('Give timing as "exact" or "flexible".')
    return written


def _timing(written: JsonObject, previous: routines.Routine | None) -> routines.Timing | None:
    if previous is not None and not any(field in written for field in _TIMING_FIELDS):
        return None
    if previous is not None:
        base = previous.saved_timing
    else:
        base = routines.EXACT if written.get("at") else routines.FLEXIBLE
    kind = written.get("timing") or base.kind
    early, late = written.get("earlyMinutes"), written.get("lateMinutes")
    if kind == "exact" and (early is not None or late is not None):
        raise ValueError(
            "earlyMinutes and lateMinutes go with flexible timing; leave them out for exact."
        )
    return routines.Timing(
        "flexible" if kind == "flexible" else "exact",
        base.early_minutes if early is None else int(early),
        base.late_minutes if late is None else int(late),
    )


def _refused(action: RoutineAction, args: JsonObject, context: ToolContext) -> str | None:
    task = context.run_state.task
    assert task is not None
    users_own = the_users_own(context)
    if action is RoutineAction.RUN and not users_own:
        return (
            "A routine runs now only when the user asks in their chat, Compose or a card's "
            "discussion; otherwise it runs at its trigger. To look again sooner, bring a "
            "schedule's next run earlier with update's next_run."
        )
    if action in _WRITTEN and not tasks.read_skill(context.database, task.id, WRITING_ROUTINES):
        return f"Read the {WRITING_ROUTINES} skill first, then {action} the routine following it."
    if action in _SWITCHES_AND_EDITS and _another_routine(args, context):
        return (
            "A routine's run changes only its own routine (its id is in This routine); Atlas "
            "changes the others."
        )
    if action is RoutineAction.CREATE and not args.get("goal") and not users_own:
        return (
            "Outside the user's chat and Compose a new routine carries on Atlas's own work: "
            "give its goal, and an ending (ends_at, or a 'Finished when:' line)."
        )
    if action is RoutineAction.CREATE and args.get("goal") and not _ends(args):
        return (
            "A routine for Atlas's own follow-up must end: give ends_at, or end its "
            "prompt with a line saying when it is finished (Finished when: …)."
        )
    if action is RoutineAction.CREATE:
        return one_watch.refused_routine(args, context)
    return None


def _another_routine(args: JsonObject, context: ToolContext) -> bool:
    assert context.run_state.task is not None
    root = tasks.root(context.database, context.run_state.task)
    if root.subagent_type != "routineRun":
        return False
    own = routines.of_task(context.database, root.id)
    named = args.get("id")
    if own is None or not isinstance(named, str):
        return True
    return named != own.id and not any(
        origin.source_routine_id == own.id
        for origin in routine_automation.origins(context.database, named)
    )


def _woken_by_someone_else(context: ToolContext) -> bool:
    task = context.run_state.task
    assert task is not None
    return context.action.reviewed_card_id is None and observations.woken_by_an_outside_message(
        context.database, tasks.root(context.database, task).id
    )


async def _create(connection: RunConnection, args: JsonObject, context: ToolContext) -> RoutineView:
    """A new routine; one Atlas sets up for its own work (`goal`) goes through
    `routine_scheduling`, which reuses one with the same goal and trigger."""
    written = rpc_routines.at_its_moment(_fields(args))
    trigger = from_written(written)
    if trigger is not None:
        await drive_file_heard(_using(connection), trigger)
    if args.get("goal"):
        return _create_for_goal(connection, args, context)
    if trigger is None:
        raise ValueError("Choose a schedule, a one-off time (at) or an app event trigger.")
    trigger = await _in_a_picked_repository(connection, trigger)
    params = RoutineSaveParams.model_validate(
        {
            "name": written.get("name"),
            "instruction": written.get("instruction"),
            "description": written.get("description"),
            "trigger": trigger,
            "ends_at": written.get("ends_at"),
            **({"enabled": args["enabled"]} if isinstance(args.get("enabled"), bool) else {}),
        }
    )
    _keep_secrets_out(params)
    return rpc_routines.save_definition(connection, params, timing=_timing(args, None)).routine


async def _update(connection: RunConnection, args: JsonObject, context: ToolContext) -> RoutineView:
    previous = _existing(connection, args.get("id"))
    timing = _timing(args, previous)
    written = _fields(args)
    preserve_tz = any(field in written for field in _TRIGGER_FIELDS) and "timezone" not in written
    if preserve_tz:
        written["timezone"] = None if previous.follows_rep else previous.timezone
    written = rpc_routines.at_its_moment(written)
    if preserve_tz:
        written["timezone"] = None if previous.follows_rep else previous.timezone
    definition = routines.definition(connection.database, previous)
    saved_trigger = TRIGGER.validate_python(definition["trigger"])
    if "watches" in written and "schedule" not in written and saved_trigger.kind != "schedule":
        raise ValueError(
            "A page, feed or Hacker News trigger is watched on a schedule: give the schedule "
            "that says how often to look."
        )
    trigger = updated_trigger(written, saved_trigger)
    if trigger is not None:
        await drive_file_heard(_using(connection), trigger)
        trigger = await _in_a_picked_repository(connection, trigger)
    changes: JsonObject = {
        key: written[key]
        for key in ("name", "instruction", "description", "ends_at")
        if key in written
    }
    automation = routine_automation.find(connection.database, previous.id)
    finished = (
        rpc_routines.ended(previous, automation, connection.accounts.clock().timestamp())
        == "finished"
    )
    if trigger is not None and trigger.kind == "once":
        _apart_from_its_last_run(connection, previous.id, trigger.at)
    params = RoutineSaveParams.model_validate(
        {
            **definition,
            **changes,
            "trigger": trigger or TRIGGER.validate_python(definition["trigger"]),
            "enabled": bool(previous.enabled)
            or finished
            and trigger is not None
            and trigger.kind == "once",
        }
    )
    _keep_secrets_out(params)
    earlier = (
        _earlier_run(connection, previous, params, str(args["next_run"]))
        if isinstance(args.get("next_run"), str)
        else None
    )
    with transaction(connection.database):
        saved = rpc_routines.save_definition(
            connection,
            params,
            keeping=_this_run(context),
            by_the_user=the_users_own(context),
            timing=timing,
        ).routine
        if earlier is not None:
            routines.advance(connection.database, saved.id, earlier)
    return _view(connection, saved.id) if earlier is not None else saved


async def _in_a_picked_repository(
    connection: RunConnection, trigger: RoutineTrigger
) -> RoutineTrigger:
    if trigger.kind != "github":
        return trigger
    try:
        found = await coding_job_github.picked(_using(connection), trigger.repo)
    except coding_job_github.NotPicked:
        raise ValueError(
            f"{trigger.repo} isn't one of the Repositories the user picked for Atlas, so GitHub "
            "never tells Atlas of it: ask the user to pick it in Settings, under GitHub, or name "
            "one they picked (ListGitHubRepositories lists them)."
        ) from None
    except ProviderError as error:
        raise ValueError(
            f"GitHub couldn't list the picked Repositories just now: {error}"
        ) from None
    return trigger.model_copy(
        update={
            "repo": found.full_name,
            "connection_id": found.line.connection.id,
            "repository_id": found.repository_id,
        }
    )


def _using(connection: RunConnection) -> Using:
    return Using(connection.database, connection.accounts.providers, connection.accounts.clock)


async def _run(connection: RunConnection, args: JsonObject, context: ToolContext) -> RoutineView:
    routine = _existing(connection, args.get("id"))
    started = await rpc_routines.run(connection, RoutineActionParams(routine_id=routine.id))
    if started.status == "nothing":
        raise ValueError(started.said or "There is nothing for it to run on now.")
    if started.status not in {"started", "deduplicated"}:
        raise ValueError(_NOT_STARTED.get(started.status, "It didn't start; try again shortly."))
    return _view(connection, routine.id)


def _apart_from_its_last_run(connection: RunConnection, routine_id: str, at: float) -> None:
    started = routines.last_started(connection.database, routine_id)
    if started is not None and at < started + RUNS_APART_SECONDS:
        raise ValueError(
            "Runs of one routine start at least 5 minutes apart: give an at at least 5 minutes "
            "after its last run started."
        )


def _earlier_run(
    connection: RunConnection, previous: routines.Routine, params: RoutineSaveParams, local: str
) -> float:
    if params.trigger.kind != "schedule":
        raise ValueError(
            "next_run brings a schedule's next run earlier; give a one-off a new at instead."
        )
    moment = one_off_at(local, clock_zone(params.trigger.timezone))
    now = connection.accounts.clock().timestamp()
    if moment < now + RUNS_APART_SECONDS:
        raise ValueError("Bring the next run to at least 5 minutes from now.")
    next_at = rpc_routines.scheduled_time(params, now)
    assert next_at is not None
    if (
        previous.next_at is not None
        and previous.schedule == params.trigger.cron
        and previous.timezone == clock_zone(params.trigger.timezone)
    ):
        next_at = min(next_at, previous.next_at)
    if moment >= next_at:
        raise ValueError(
            "next_run only brings the next run earlier; it already runs by then. Change the "
            "schedule to move it later."
        )
    return moment


def _switch(action: RoutineAction) -> _Handler:

    async def switch(
        connection: RunConnection, args: JsonObject, context: ToolContext
    ) -> RoutineView:
        routine = _existing(connection, args.get("id"))
        keeping = _this_run(context)
        params = RoutineActionParams.model_validate(
            {
                "routine_id": routine.id,
                "enabled": None
                if action is RoutineAction.DELETE
                else action is RoutineAction.RESUME,
                **(
                    {
                        "stop_reason": args.get("stop_reason"),
                        "stop_note": args.get("stop_note"),
                    }
                    if action in _ENDING
                    else {}
                ),
            }
        )
        done = (
            await rpc_routines.delete(connection, params, keeping=keeping)
            if action is RoutineAction.DELETE
            else await routine_actions.set_routine(connection, params, keeping=keeping)
        )
        if not done.accepted:
            raise ValueError("That routine changed meanwhile; read it again with get.")
        return _view(connection, routine.id)

    return switch


def _mute(*, muted: bool) -> _Handler:

    async def toggle(
        connection: RunConnection, args: JsonObject, context: ToolContext
    ) -> RoutineView:
        _ = context
        routine = _existing(connection, args.get("id"))
        return await routine_actions.mute_routine(
            connection, RoutineActionParams(routine_id=routine.id, muted=muted)
        )

    return toggle


_HANDLERS: dict[RoutineAction, _Handler] = {
    RoutineAction.CREATE: _create,
    RoutineAction.UPDATE: _update,
    RoutineAction.PAUSE: _switch(RoutineAction.PAUSE),
    RoutineAction.RESUME: _switch(RoutineAction.RESUME),
    RoutineAction.MUTE: _mute(muted=True),
    RoutineAction.UNMUTE: _mute(muted=False),
    RoutineAction.DELETE: _switch(RoutineAction.DELETE),
    RoutineAction.RUN: _run,
}


def _ends(args: JsonObject) -> bool:
    ending = finished_when(str(args.get("instruction") or ""))
    return bool(args.get("at") or args.get("ends_at") or ending)


def _create_for_goal(
    connection: RunConnection, args: JsonObject, context: ToolContext
) -> RoutineView:
    goal = str(args["goal"])
    scheduled = {
        **_fields(args),
        "subject": goal,
        "reason": goal,
        "completion_condition": finished_when(str(args.get("instruction") or "")),
        **({"open_item_id": args["open_item_id"]} if "open_item_id" in args else {}),
    }
    return routine_scheduling.schedule(connection, scheduled, context, timing=_timing(args, None))


def _get(connection: RunConnection, routine_id: object) -> str:
    if routine_id:
        return json.dumps(
            _described(
                connection, _view(connection, _existing(connection, routine_id).id), runs=True
            )
        )
    listed = routines.users_routines(connection.database)
    return json.dumps(
        {
            "routines": [
                {
                    key: value
                    for key, value in _described(connection, _view(connection, r.id)).items()
                    if key != "prompt"
                }
                for r in listed
            ],
            "connected_accounts": [
                {"id": c.id, "name": c.described, "provider": c.provider, "state": c.state}
                for c in connections.list_connections(connection.database)
            ],
            "built_in_sources": BUILT_IN_SOURCES,
        }
    )


def _held(
    connection: RunConnection,
    action: RoutineAction,
    args: JsonObject,
    written: JsonObject,
    context: ToolContext,
) -> str:
    names: dict[str, str] = {}
    previous = None
    if action is not RoutineAction.CREATE:
        previous = _existing(connection, written.get("id"))
        names[previous.id] = previous.name
    if action in _WRITTEN:
        from_written(rpc_routines.at_its_moment(_fields(written)))
        _timing(written, previous)
    proposed = json.loads(action_review.propose(UPDATE_ROUTINE, args, context, names=names))
    return json.dumps({**proposed, "message": _HELD} if "approval_id" in proposed else proposed)


def the_users_own(context: ToolContext) -> bool:
    """A conversation of the user's: their chat, a Compose ask, or their discussion of a card
    (`execution.ask`), where they may ask to run its routine again or change it; never a
    Subagent's work."""
    task = context.run_state.task
    assert task is not None
    return task.parent_id is None and (
        context.run_state.trigger in {"chat", "compose"}
        or execution_cards.rep_discussion(context.database, task.id, context.session_id)
    )


def _this_run(context: ToolContext) -> frozenset[str]:
    task = context.run_state.task
    assert task is not None
    root = tasks.root(context.database, task)
    return frozenset(each.id for each in tasks.with_subagents(context.database, root.id))


def _existing(connection: RunConnection, routine_id: object) -> routines.Routine:
    routine = routines.find(connection.database, str(routine_id)) if routine_id else None
    if routine is None or routine.deleted:
        raise ValueError("No routine has that id; list them with get and no id.")
    return routine


def _view(connection: RunConnection, routine_id: str) -> RoutineView:
    routine = routines.find(connection.database, routine_id)
    assert routine is not None
    return rpc_routines.view(
        connection.database, routine, now=connection.accounts.clock().timestamp()
    )


def _described(connection: RunConnection, view: RoutineView, *, runs: bool = False) -> JsonObject:
    routine = routines.find(connection.database, view.id)
    assert routine is not None
    timing = routine.saved_timing
    trigger = view.trigger.model_dump(mode="json") if view.trigger else None
    described: JsonObject = {
        "id": view.id,
        "name": view.name,
        **({"teammate_id": view.teammate_id} if view.teammate_id is not None else {}),
        "description": view.description,
        "prompt": view.instruction,
        "schedule": routine.schedule,
        "trigger": trigger,
        "timing": timing.kind,
        **(
            {"earlyMinutes": timing.early_minutes, "lateMinutes": timing.late_minutes}
            if timing.kind == "flexible"
            else {}
        ),
        "ends_at": view.ends_at,
        "timezone": view.timezone,
        "state": _state(view),
        "muted": view.muted,
        "run_count": view.run_count,
        "failure_count": view.failure_count,
        **({"stop_reason": view.stop_reason} if view.stop_reason is not None else {}),
        **({"stop_note": view.stop_note} if view.stop_note is not None else {}),
        "next_at": view.next_at,
        "next_run": _on_its_clock(view.next_at, view.timezone),
        "revision": view.revision,
    }
    if view.automation is not None:
        described["set_up_by"] = f"Atlas, following up its own work: {view.automation.subject}"
    if runs:
        described["recent_runs"] = [
            {
                "at": run.created_at,
                "status": run.status,
                "result": (run.result or "")[:_RUN_RESULT_CHARS],
            }
            for run in view.runs[:_RECENT_RUNS]
        ]
    return described


def _on_its_clock(moment: float | None, timezone: str) -> str | None:
    if moment is None:
        return None
    return on_rep_clock(datetime.fromtimestamp(moment, UTC), ZoneInfo(timezone))


def _state(view: RoutineView) -> str:
    if view.deleted:
        return "deleted"
    if view.ended:
        return f"ended ({view.ended})"
    if view.enabled:
        return "on (muted)" if view.muted else "on"
    return "paused"


def _fields(args: JsonObject) -> JsonObject:
    return {
        key: value
        for key, value in args.items()
        if key in {"name", "instruction", "description", "ends_at", *_TRIGGER_FIELDS}
        and value is not None
    }


def _keep_secrets_out(params: RoutineSaveParams) -> None:
    if carries_a_secret(params.model_dump_json()):
        raise ValueError("Keep passwords, keys and private signed links out of routines.")
