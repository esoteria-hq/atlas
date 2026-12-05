"""`UpdateRoutine`: the user's routines created, read and changed from chat, Compose, a card's
discussion and every run of Atlas's own, saved with no yes once the writing-routines skill was read
in the same run, and each one saved or changed confirmed in Atlas's own words in that conversation,
with no card (docs/adr/2026-10-29-routines-save-without-a-yes.md; the user, 2026-11-06). It takes
a plain shape (a prompt, a schedule in the user's local time or a trigger, and a timing) and
reads it as the four fields a routine is underneath, plus its timing. A routine Atlas sets up for
its own work (`goal`, which every create outside the user's own conversations needs) must end, and
reuses one with the same goal and trigger (`routine_scheduling`). A run that changes or ends its
own routine carries on to its result."""

import asyncio
import json
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, cast
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from atlas.api import one_watch, reminder_items, routine_scheduling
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
    DELETE = "delete"
    RUN = "run"


# No card shows it in the chat (the user, 2026-11-06): Atlas's own words confirm it,
# without telling the user how to change it.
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
    # The user can't reach a deleted routine: the Routines page lists none (ESO-438).
    RoutineAction.DELETE: (
        "Deleted: the Routines page has no way to bring it back. If the user wants it again, set "
        "it up again. Don't say they can get it back or that it's still on Routines."
    ),
    RoutineAction.RUN: "A run of it started now; its result comes the way its results always do.",
}
# But the Morning brief's switch on Routines brings it back (`brief_handlers.configure`).
_MORNING_BRIEF_DELETED = (
    "Deleted: the Morning brief is off. The Morning brief switch on the Routines page brings it "
    "back."
)
# The actions written by the writing-routines skill, and those a run woken by someone else's
# message holds on a card (docs/adr/2026-10-29-routines-save-without-a-yes.md).
_WRITTEN = frozenset({RoutineAction.CREATE, RoutineAction.UPDATE})
# What changes a routine already saved, which a routine's run may do to its own alone.
_SWITCHES_AND_EDITS = frozenset(
    {RoutineAction.UPDATE, RoutineAction.PAUSE, RoutineAction.RESUME, RoutineAction.DELETE}
)
# What stops a routine's runs, after which the Open items and Rolodex pages that may count on it
# are named (`reminder_items`).
_ENDING = frozenset({RoutineAction.PAUSE, RoutineAction.DELETE})
_HELD_ACTIONS = frozenset(
    {
        RoutineAction.CREATE,
        RoutineAction.UPDATE,
        RoutineAction.PAUSE,
        RoutineAction.RESUME,
        RoutineAction.DELETE,
    }
)
# The flat fields a routine's trigger is read from (`routine_triggers.from_written`), which the
# tool's schedule, at, trigger and research_poll_seconds become (`_written`).
_TRIGGER_FIELDS = (
    "schedule",
    "at",
    "timezone",
    "event",
    "github",
    "watches",
    "research_poll_seconds",
)
# The tool's names for a github trigger's filters, as the trigger keeps them.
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
        "enabled",
        "ends_at",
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
# Why a Run now didn't start a run, by its admission (`scheduler.enqueue`).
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
        return tool_error("Choose create, get, update, pause, resume, delete or run.")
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
        if action is RoutineAction.CREATE and not written.get("goal"):
            routines.ask_in(context.database, view.id, context.session_id)
        routine_cards.shown(
            context.database, context.session_id, view.id, context.clock().timestamp()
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
    """For a routine deleted or paused, the open items and Rolodex pages that may count on it
    and what the model is told to do about them (`reminder_items`); nothing when none does."""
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
    """The call as the routine's fields are read: its prompt as the instruction, its schedule as a
    five-field cron, and its trigger as an app `event` or the `watches` of a schedule. A trigger
    with no type but a source is an event, as the old `event` argument wrote one. ValueError for
    a trigger or timing that can't be one."""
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
    """The timing to save: what the call gives over the routine's own; for a new routine with
    none given, flexible, or exact for a dated one-off. None when an update gives none, so a
    moved routine keeps its timing. ValueError for minutes given to an exact routine."""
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
    """Why this call can't be made from this run, or None: running a routine now is the user's
    ask, a create or update follows the writing-routines skill read in this run, and a routine
    Atlas sets up for its own work names its goal and ends."""
    task = context.task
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
    """Whether a routine's run (a routineRun Subagent) names a routine other than its own or a
    follow-up one of its runs set up."""
    assert context.task is not None
    root = tasks.root(context.database, context.task)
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
    """Whether someone else's message started this run, so a routine change waits on its card;
    the call the user allowed on that card (`reviewed_card_id`) goes ahead."""
    task = context.task
    assert task is not None
    return context.reviewed_card_id is None and observations.woken_by_an_outside_message(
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
    """The saved routine with only what `args` change; one that names no trigger keeps its
    trigger, one that names no timing keeps its timing, and the zone it keeps stays. A one-off
    that already ran, given a new time, runs again then. Outside the user's own conversations it
    is Atlas's edit, which keeps a routine Atlas set up for its goal Atlas's own."""
    previous = _existing(connection, args.get("id"))
    timing = _timing(args, previous)
    written = _fields(args)
    if any(field in written for field in _TRIGGER_FIELDS):
        written["timezone"] = None if previous.follows_rep else previous.timezone
    written = rpc_routines.at_its_moment(written)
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
    """A github trigger with the GitHub account and id of the picked Repository its repo names,
    by its name there; any other trigger as it is. ValueError for a Repository the user didn't
    pick."""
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
    """A run of the routine now, as the user's Run now on Routines starts one."""
    routine = _existing(connection, args.get("id"))
    started = await rpc_routines.run(connection, RoutineActionParams(routine_id=routine.id))
    if started.status == "nothing":
        raise ValueError(started.said or "There is nothing for it to run on now.")
    if started.status not in {"started", "deduplicated"}:
        raise ValueError(_NOT_STARTED.get(started.status, "It didn't start; try again shortly."))
    return _view(connection, routine.id)


def _apart_from_its_last_run(connection: RunConnection, routine_id: str, at: float) -> None:
    """A one-off's new time keeps its runs `RUNS_APART_SECONDS` apart: a run can't set its own
    routine to run again less than 5 minutes after it started."""
    started = routines.last_started(connection.database, routine_id)
    if started is not None and at < started + RUNS_APART_SECONDS:
        raise ValueError(
            "Runs of one routine start at least 5 minutes apart: give an at at least 5 minutes "
            "after its last run started."
        )


def _earlier_run(
    connection: RunConnection, previous: routines.Routine, params: RoutineSaveParams, local: str
) -> float:
    """Validate a schedule's earlier next run before saving anything: at least five minutes
    from now and before its next scheduled occurrence; ValueError otherwise."""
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
    """Pause, resume or delete: the calling run and its Subagents carry on when it is their own
    routine."""

    async def switch(
        connection: RunConnection, args: JsonObject, context: ToolContext
    ) -> RoutineView:
        routine = _existing(connection, args.get("id"))
        keeping = _this_run(context)
        params = RoutineActionParams(
            routine_id=routine.id,
            enabled=None if action is RoutineAction.DELETE else action is RoutineAction.RESUME,
        )
        done = (
            await rpc_routines.delete(connection, params, keeping=keeping)
            if action is RoutineAction.DELETE
            else await rpc_routines.change(connection, params, keeping=keeping)
        )
        if not done.accepted:
            raise ValueError("That routine changed meanwhile; read it again with get.")
        return _view(connection, routine.id)

    return switch


_HANDLERS: dict[RoutineAction, _Handler] = {
    RoutineAction.CREATE: _create,
    RoutineAction.UPDATE: _update,
    RoutineAction.PAUSE: _switch(RoutineAction.PAUSE),
    RoutineAction.RESUME: _switch(RoutineAction.RESUME),
    RoutineAction.DELETE: _switch(RoutineAction.DELETE),
    RoutineAction.RUN: _run,
}


def _ends(args: JsonObject) -> bool:
    """Whether a follow-up Atlas sets up ends: a one-off, an end date or a "Finished when:"
    line in its prompt."""
    ending = finished_when(str(args.get("instruction") or ""))
    return bool(args.get("at") or args.get("ends_at") or ending)


def _create_for_goal(
    connection: RunConnection, args: JsonObject, context: ToolContext
) -> RoutineView:
    """Atlas's own follow-up: a one-off, or one that ends by a date or by its instruction's
    "Finished when:" line; its timing is Atlas's to move, and a routine with the same goal and
    trigger is reused (`routine_scheduling.schedule`)."""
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
    """One routine as saved, with its recent runs; with no id, every routine in brief, the
    connected accounts an event trigger can use and what Atlas keeps itself (the Rolodex)."""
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
    """The change as a card the user decides with Allow once or Deny, its routine named; checked
    first as far as it can be without saving (`written`, the call `args` as its fields are read),
    so the card never holds a change that can't be made. Allowing it makes exactly this call
    (`action_review.execute`)."""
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
    task = context.task
    assert task is not None
    return task.parent_id is None and (
        context.trigger in {"chat", "compose"}
        or execution_cards.rep_discussion(context.database, task.id, context.session_id)
    )


def _this_run(context: ToolContext) -> frozenset[str]:
    """The calling run and its Subagents, which carry on when it changes or ends its own
    routine."""
    task = context.task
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
    """A routine as the model reads it: its prompt, schedule or trigger, timing, end date and next
    run on its own clock, who set it up, where it stands and, with `runs`, how its latest runs
    went."""
    routine = routines.find(connection.database, view.id)
    assert routine is not None
    timing = routine.saved_timing
    trigger = view.trigger.model_dump(mode="json") if view.trigger else None
    described: JsonObject = {
        "id": view.id,
        "name": view.name,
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
    """A routine's time as the user reads it, on the routine's clock."""
    if moment is None:
        return None
    return on_rep_clock(datetime.fromtimestamp(moment, UTC), ZoneInfo(timezone))


def _state(view: RoutineView) -> str:
    if view.deleted:
        return "deleted"
    if view.ended:
        return f"ended ({view.ended})"
    return "on" if view.enabled else "paused"


def _fields(args: JsonObject) -> JsonObject:
    """What the model wrote of the routine itself, as `_written` reads it: no action, id, timing
    or goal bookkeeping."""
    return {
        key: value
        for key, value in args.items()
        if key in {"name", "instruction", "description", "ends_at", *_TRIGGER_FIELDS}
        and value is not None
    }


def _keep_secrets_out(params: RoutineSaveParams) -> None:
    if carries_a_secret(params.model_dump_json()):
        raise ValueError("Keep passwords, keys and private signed links out of routines.")
