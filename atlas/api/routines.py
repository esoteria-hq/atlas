"""Routine RPC operations and admission to the durable task executor."""

import json
import sqlite3
from collections.abc import Collection
from contextlib import suppress
from typing import Protocol, cast
from zoneinfo import ZoneInfoNotFoundError

from pydantic import ValidationError

from atlas.api import event_choices, routine_canvases, routine_needs, teammate_routines
from atlas.api.brief_cadence import built_in_cadence
from atlas.api.brief_execution import SKILLS, stop_automatic
from atlas.api.brief_run_now import run_now
from atlas.api.contracts.briefs import BriefKind
from atlas.api.contracts.routines import (
    EventIngestParams,
    RoutineActionParams,
    RoutineActionResult,
    RoutineCardsParams,
    RoutineCardsResult,
    RoutineCheck,
    RoutineEnd,
    RoutineFixParams,
    RoutineFixResult,
    RoutineLinkedCanvas,
    RoutineListParams,
    RoutineListResult,
    RoutineMemoryView,
    RoutineReadParams,
    RoutineReadResult,
    RoutineRunResult,
    RoutineRunsListed,
    RoutineRunWordsShown,
    RoutineSaveParams,
    RoutineSaveResult,
    RoutineView,
    SkippedOccurrence,
)
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.month_worth import month_benefits, routine_worth, routines_worth
from atlas.api.routine_event_coverage import drive_file_heard
from atlas.api.routine_run_words import documents_of, words_of
from atlas.api.routine_triggers import read_trigger, starts_on
from atlas.api.rpc_errors import RpcError
from atlas.api.task_views import view as task_view
from atlas.connections.reach import Using
from atlas.harness.agent import Agent, Clock
from atlas.harness.openai_transport import ModelError
from atlas.integrations import custom_webhooks
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.providers import Providers
from atlas.proactive import routine_dispatch
from atlas.proactive.schedules import clock_zone, next_run, one_off_at
from atlas.store import (
    coordinator_reports,
    github_events,
    next_checks,
    open_item_checks,
    routine_automation,
    routine_cards,
    routine_memory,
    routine_money,
    routine_states,
    routine_stuck,
    routines,
    tasks,
    work_area_rules,
)
from atlas.store.db import transaction
from atlas.store.lifecycles import ROUTINE_AUTOMATION
from atlas.store.sessions import JsonObject
from atlas.tools.routines import WRITING_ROUTINES
from atlas.tools.skills import instructions_of


class RoutineAccounts(Protocol):
    @property
    def clock(self) -> Clock: ...
    @property
    def cloud_computer(self) -> CloudComputer | None: ...


class Connection(Protocol):
    @property
    def database(self) -> sqlite3.Connection: ...
    @property
    def agent(self) -> Agent: ...
    @property
    def accounts(self) -> RoutineAccounts: ...


class RunAccounts(RoutineAccounts, Protocol):
    @property
    def providers(self) -> Providers: ...


class RunConnection(Connection, Protocol):
    @property
    def accounts(self) -> RunAccounts: ...


def view(
    connection: sqlite3.Connection,
    routine: routines.Routine,
    *,
    now: float,
    run_results: bool = True,
    run_words: RoutineRunWordsShown = "whole",
) -> RoutineView:
    """The routine as Routines shows it, its memory started (`settle_memory`) first."""
    settle_memory(connection, routine)
    return shown(connection, routine, now=now, run_results=run_results, run_words=run_words)


def settle_memory(connection: sqlite3.Connection, routine: routines.Routine) -> None:
    """Start or move the routine's memory to its current scope; one already there writes nothing."""
    scope = routines.memory_scope(connection, routine)
    row = connection.execute(
        "SELECT scope FROM routine_memory WHERE routine_id=?", (routine.id,)
    ).fetchone()
    if row is None or row[0] != scope:
        with transaction(connection):
            routine_memory.ensure(connection, routine.id, scope)


def shown(
    connection: sqlite3.Connection,
    routine: routines.Routine,
    *,
    now: float,
    run_results: bool = True,
    run_words: RoutineRunWordsShown = "whole",
    runs_listed: RoutineRunsListed = "all",
    benefits: routine_money.RoutinesMoney | None = None,
    counts: dict[str, tuple[int, int]] | None = None,
    linked_canvases: dict[str, list[RoutineLinkedCanvas]] | None = None,
) -> RoutineView:
    """The routine as Routines shows it, with what its work put in play in the user's month at
    `now`; without `run_results`, each run's result is left empty. Reads only."""
    from atlas.api.routine_actions import automation_view, stuck_view

    checks = routine_memory.checks(connection, routine.id)
    if runs_listed == "newest":
        runs, runs_left_out = routines.newest_runs(connection, routine.id)
        kept = {task.id for task in runs}
        checks = [check for check in checks if check["task_id"] in kept]
    else:
        runs, runs_left_out = routines.runs(connection, routine.id), False
    run_count, failure_count = (
        counts.get(routine.id, (0, 0))
        if counts is not None
        else routines.run_counts_by_routine(connection, [routine.id]).get(routine.id, (0, 0))
    )
    return RoutineView.model_validate(
        {
            "id": routine.id,
            "name": routine.name,
            "teammate_id": routine.teammate_id,
            "area": work_area_rules.routine_area(connection, routine.id),
            "instruction": routine.instruction,
            "description": routine.description,
            "trigger": routines.trigger(routine),
            "ends_at": routine.ends_at,
            "timezone": routine.timezone,
            "enabled": routine.enabled,
            "muted": bool(routine.muted),
            "stop_reason": routine.stop_reason,
            "stop_note": routine.stop_note,
            "run_count": run_count,
            "failure_count": failure_count,
            "stuck": stuck_view(connection, routine.id),
            "next_at": routine.next_at,
            "deleted": routine.deleted,
            "revision": routine.revision,
            "max_delay_seconds": routine.max_delay_seconds,
            "automation": automation_view(connection, routine.id),
            "built_in": routine.id in {"brief:" + k for k in SKILLS},
            "ended": ended(routine, routine_automation.find(connection, routine.id), now),
            "cadence": built_in_cadence(connection, routine.id),
            "checks": [RoutineCheck.model_validate(c) for c in checks],
            "memory": RoutineMemoryView.model_validate(
                routine_memory.summary(connection, routine.id)
            ),
            "runs": [
                task_view(connection, task).model_copy(update={} if run_results else {"result": ""})
                for task in runs
            ],
            "runs_left_out": runs_left_out,
            "documents": documents_of(connection, [task.id for task in runs]),
            "run_words": words_of(connection, routine, runs, run_words),
            "skipped": [
                SkippedOccurrence.model_validate(item)
                for item in routines.skipped(connection, routine.id)
            ],
            "worth": routine_worth(connection, routine.id, now, benefits),
            "linked_canvases": routine_canvases.for_routine(
                connection, routine.id, linked_canvases
            ),
        }
    )


async def list_routines(connection: Connection, params: RoutineListParams) -> RoutineListResult:
    for routine in _listed(connection.database, params):
        settle_memory(connection.database, routine)
    return routines_shown(connection, params)


def routines_shown(connection: Connection, params: RoutineListParams) -> RoutineListResult:
    """What routine.list answers once each listed routine's memory is started; reads only."""
    now = connection.accounts.clock().timestamp()
    benefits = month_benefits(connection.database, now)
    listed = _listed(connection.database, params)
    routine_ids = [r.id for r in listed]
    counts = routines.run_counts_by_routine(connection.database, routine_ids)
    linked_canvases = routine_canvases.map_by_routine(connection.database, routine_ids)
    return RoutineListResult(
        routines=[
            shown(
                connection.database,
                r,
                now=now,
                run_results=params.run_results,
                run_words=params.run_words,
                runs_listed=params.runs,
                benefits=benefits,
                counts=counts,
                linked_canvases=linked_canvases,
            )
            for r in listed
        ],
        worth=routines_worth(connection.database, now, benefits),
    )


def _listed(database: sqlite3.Connection, params: RoutineListParams) -> list[routines.Routine]:
    return [
        r
        for r in (
            [
                routines.find(database, row[0])
                for row in database.execute("SELECT id FROM routines ORDER BY created_at DESC")
            ]
            if params.include_deleted
            else routines.list_routines(database)
        )
        if r is not None
        and (params.routine_id is None or r.id == params.routine_id)
        and (params.teammate_id is None or r.teammate_id == params.teammate_id)
        and not database.execute(
            "SELECT 1 FROM open_item_checks WHERE routine_id=?", (r.id,)
        ).fetchone()
    ]


async def cards(connection: Connection, params: RoutineCardsParams) -> RoutineCardsResult:
    now = connection.accounts.clock().timestamp()
    return RoutineCardsResult(
        routines=[
            view(connection.database, routine, now=now)
            for routine_id in routine_cards.in_session(connection.database, params.session_id)
            if (routine := routines.find(connection.database, routine_id))
        ]
    )


async def save(connection: RunConnection, params: RoutineSaveParams) -> RoutineSaveResult:
    if not _same_trigger_as_saved(connection.database, params):
        using = Using(connection.database, connection.accounts.providers, connection.accounts.clock)
        try:
            await drive_file_heard(using, params.trigger)
        except ValueError as error:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return save_definition(connection, params)


def _same_trigger_as_saved(database: sqlite3.Connection, params: RoutineSaveParams) -> bool:
    """Whether an edit keeps the routine's saved trigger, which was checked when it was saved."""
    saved = routines.find(database, params.id) if params.id else None
    kept = (routines.trigger(saved) or {}) if saved else None
    return kept is not None and all(
        kept.get(field) == getattr(params.trigger, field, None)
        for field in ("kind", "source", "connection_id", "resource")
    )


def scheduled_time(params: RoutineSaveParams, now: float) -> float | None:
    """The routine's first run at `now`, None for one an app event or GitHub starts; ValueError
    for a time or end date that has passed, or an end date before the first run."""
    trigger = params.trigger
    if trigger.kind == "schedule":
        next_at = next_run(trigger.cron, clock_zone(trigger.timezone), now)
    elif trigger.kind == "once":
        next_at = trigger.at
        if next_at <= now:
            raise ValueError("The next run must be in the future.")
    else:
        next_at = None
    if params.ends_at is not None and params.ends_at <= max(now, next_at or now):
        raise ValueError("The end date must come after the routine's first run.")
    return next_at


def save_definition(
    connection: Connection,
    params: RoutineSaveParams,
    *,
    keeping: Collection[str] = (),
    by_the_user: bool = True,
    timing: routines.Timing | None = None,
) -> RoutineSaveResult:
    """Atomically persist a validated definition without suspension; stale revisions are refused.
    The tasks in `keeping` (a run changing its own routine) carry on; its other event work is
    fenced. An edit not `by_the_user` (Atlas's own: a run's repair, the one-off rewrite) keeps a
    routine Atlas set up for its goal Atlas's own (`routine_edits.synchronize`). With no `timing`
    a routine keeps its own (a new one is exact)."""
    from atlas.api import routine_edits
    from atlas.api.routine_readiness import check

    now = connection.accounts.clock().timestamp()
    if params.id in {"brief:" + k for k in SKILLS}:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Change built-in timing in brief settings and its workflow through its personal skill.",
        )
    try:
        previous = routines.find(connection.database, params.id) if params.id else None
        if params.id and previous is None:
            raise ValueError("That routine no longer exists.")
        if previous and "ends_at" not in params.model_fields_set:
            params.ends_at = previous.ends_at
        if params.enabled is None:
            params.enabled = bool(previous.enabled) if previous else starts_on(params.trigger)
        next_at = scheduled_time(params, now)
        previous_scope = routines.memory_scope(connection.database, previous) if previous else None
        if previous and (
            previous.deleted
            or (
                params.expected_revision is not None
                and previous.revision != params.expected_revision
            )
        ):
            raise ValueError("The routine changed. Review a fresh proposal.")
        check(connection, params)
        trigger = params.trigger
        named = trigger.timezone if trigger.kind == "schedule" or trigger.kind == "once" else None
        with transaction(connection.database):
            routine = routines.save(
                connection.database,
                routine_id=params.id,
                name=params.name,
                instruction=params.instruction,
                description=params.description,
                schedule=trigger.cron if trigger.kind == "schedule" else None,
                timezone=clock_zone(named),
                enabled=params.enabled,
                next_at=next_at,
                now=now,
                max_delay_seconds=params.max_delay_seconds,
                trigger_json=trigger.model_dump_json(),
                ends_at=params.ends_at,
                follows_rep=named is None,
                timing=timing,
            )
            routine_edits.synchronize(
                connection.database,
                previous,
                routine,
                previous_scope,
                params,
                now,
                by_the_user=by_the_user,
            )
            new_scope = routines.memory_scope(connection.database, routine)
            if (
                previous is not None
                and previous_scope is not None
                and params.preserve_memory
                and routine_memory.watched(routines.trigger(previous) or {})
                == routine_memory.watched(routines.trigger(routine) or {})
            ):
                routine_memory.carry_scope(
                    connection.database, routine.id, previous_scope, new_scope
                )
            routine_memory.ensure(connection.database, routine.id, new_scope)
            teammate_routines.bind_from_save(connection.database, routine.id, params)
    except (ValueError, ZoneInfoNotFoundError) as error:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    current = routines.find(connection.database, routine.id) or routine
    if current.enabled:
        custom_webhooks.arm(current.id)
    event_choices.fence(connection.agent, connection.database, routine.id, now, keeping=keeping)
    teammate_routines.notify_routine_changed(
        connection,
        connection.database,
        current.id,
        teammate_ids=(previous.teammate_id if previous else None, current.teammate_id),
    )
    return RoutineSaveResult(routine=view(connection.database, current, now=now))


async def run(connection: RunConnection, params: RoutineActionParams) -> RoutineRunResult:
    routine = routines.find(connection.database, params.routine_id)
    if routine is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
    if routine.id in {"brief:" + k for k in SKILLS}:
        if routine.deleted:
            return RoutineRunResult(status="off")
        accounts = connection.accounts
        try:
            return await run_now(
                connection.agent,
                Using(connection.database, accounts.providers, accounts.clock),
                cast(BriefKind, routine.id.removeprefix("brief:")),
            )
        except (ValueError, OSError) as error:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, str(error)) from error
    return RoutineRunResult.model_validate(
        routine_dispatch.enqueue(
            connection.agent,
            connection.database,
            routine,
            connection.accounts.clock().timestamp(),
            routine_dispatch.EnqueueOptions(dry_run=params.dry_run),
        ),
        from_attributes=True,
    )


async def reset_memory(
    connection: RunConnection, params: RoutineActionParams
) -> RoutineActionResult:
    routine = routines.find(connection.database, params.routine_id)
    if routine is None or routine.deleted:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
    with transaction(connection.database):
        routine_memory.reset(connection.database, routine.id)
    return RoutineActionResult(accepted=True)


def ended(
    routine: routines.Routine, automated: routine_automation.Automation | None, now: float
) -> RoutineEnd | None:
    """Why switching the routine on can't make it run again at `now`, or None while it can: its
    goal ended or its end date passed ("ended"), or its one-off ran ("finished")."""
    if automated and automated.state in ROUTINE_AUTOMATION.group("over"):
        return "ended"
    if routine.id in {"brief:" + k for k in SKILLS}:
        return None
    if routine.ends_at is not None and routine.ends_at <= now:
        return "ended"
    if (
        routine.schedule is None
        and routine.next_at is None
        and not (automated and automated.state == "paused")
        and json.loads(routine.trigger_json).get("kind") not in {"event", "github"}
    ):
        return "finished"
    return None


_ENDED_REFUSALS: dict[RoutineEnd, str] = {
    "ended": "This routine has ended. Give it a new end date or goal before switching it on.",
    "finished": "Reschedule this completed one-off routine before enabling it.",
}


async def fix(connection: Connection, params: RoutineFixParams) -> RoutineFixResult:
    """The user fixed the stuck routine: their answer goes to the
    Coordinator, which writes it into the instruction; any other fix clears it. Either way it runs
    once at once. Refused when it isn't stuck, or isn't waiting on an answer when given one."""
    database = connection.database
    stuck = routine_stuck.find(database, params.routine_id)
    if stuck is None or (params.answer is not None) != (stuck.fix == "answer"):
        return RoutineFixResult(accepted=False)
    now = connection.accounts.clock().timestamp()
    with transaction(database):
        task_id = routine_stuck.stuck_on(database, params.routine_id)
        if params.answer is not None and task_id is not None:
            coordinator_reports.answered(database, task_id, params.answer.strip(), now)
        else:
            routine_stuck.fixed(database, params.routine_id, now)
    teammate_routines.notify_routine_changed(connection, database, params.routine_id)
    return RoutineFixResult(accepted=True)


async def change(
    connection: Connection, params: RoutineActionParams, *, keeping: Collection[str] = ()
) -> RoutineActionResult:
    """Pause or resume the routine; pausing holds its runs but the tasks in `keeping` (a run
    pausing its own routine)."""
    routine = routines.find(connection.database, params.routine_id)
    automated = routine_automation.find(connection.database, params.routine_id)
    if params.enabled and routine_automation.blocked_by_origin(
        connection.database, params.routine_id
    ):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Resume the originating goal first.")
    now = connection.accounts.clock().timestamp()
    untracked = open_item_checks.untracked_item(connection.database, params.routine_id)
    if params.enabled and untracked:
        next_checks.resume(connection.database, untracked, now)
        return RoutineActionResult(accepted=True)
    if params.enabled and routine and (end := ended(routine, automated, now)):
        raise RpcError(RpcErrorCode.INVALID_PARAMS, _ENDED_REFUSALS[end])
    if params.enabled is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "Provide the routine switch.")
    if params.enabled and routine:
        from atlas.api.retired_routine_sources import unsupported
        from atlas.api.routine_readiness import check_custom_webhooks

        if unsupported(routine):
            raise RpcError(
                RpcErrorCode.INVALID_PARAMS,
                "That app no longer tells Atlas of changes. Choose a set time instead.",
            )

        check_custom_webhooks(connection, routine.id, routines.trigger(routine), enabled=True)
    routine_trigger = routines.trigger(routine) if routine else None
    enabled = params.enabled and not (
        automated
        and automated.state == "paused"
        and routine
        and (routine_trigger is None or routine_trigger.get("kind") != "event")
        and routine.schedule is None
        and routine.next_at is None
    )
    stopped: list[tasks.Task] = []
    paused: list[str] = []
    with transaction(connection.database):
        changed = connection.database.execute(
            ("UPDATE routines SET enabled=?,revision=revision+1 WHERE id=? AND deleted=0"),
            (enabled, params.routine_id),
        ).rowcount
        if changed and params.enabled and routine and automated is None:
            _start_again(connection, routine)
    if changed and params.enabled is False:
        kind = next((kind for kind in SKILLS if params.routine_id == "brief:" + kind), None)
        if kind:
            stop_automatic(
                connection.agent,
                connection.database,
                cast(BriefKind, kind),
                connection.accounts.clock().timestamp(),
            )
        else:
            stopped = _stopped_runs(
                connection,
                params.routine_id,
                unstarted_only=True,
                cancel_derived=False,
                keeping=keeping,
            )
        with transaction(connection.database):
            paused = routine_automation.pause_tree(
                connection.database,
                params.routine_id,
                connection.accounts.clock().timestamp(),
                keeping=keeping,
            )
    elif changed and params.enabled:
        custom_webhooks.arm(params.routine_id)
        with transaction(connection.database):
            routine_automation.resume_tree(
                connection.database,
                params.routine_id,
                connection.accounts.clock().timestamp(),
                next_run,
            )
    if changed and routine:
        event_choices.controls(
            connection.agent,
            connection.database,
            routine,
            bool(params.enabled),
            connection.accounts.clock().timestamp(),
            keeping=keeping,
        )
    # Waits on the cloud computer only after every write of the press (formal/routines).
    await _revoked(connection, stopped)
    await _interrupt_tasks(connection, paused)
    return RoutineActionResult(accepted=bool(changed))


def _start_again(connection: Connection, routine: routines.Routine) -> None:
    routine_states.switched_on(connection.database, routine.id)
    now = connection.accounts.clock().timestamp()
    if (
        routine.id not in {"brief:" + k for k in SKILLS}
        and routine.schedule
        and (routine.next_at is None or routine.next_at <= now)
    ):
        connection.database.execute(
            "UPDATE routines SET next_at=? WHERE id=?",
            (next_run(routine.schedule, routine.timezone, now), routine.id),
        )


async def stop(connection: Connection, params: RoutineActionParams) -> RoutineActionResult:
    if routines.find(connection.database, params.routine_id) is None:
        return RoutineActionResult(accepted=False)
    with transaction(connection.database):
        ids = routine_automation.stop_tree(
            connection.database, params.routine_id, connection.accounts.clock().timestamp()
        )
    await after_stop(connection, params.routine_id, ids)
    return RoutineActionResult(accepted=True)


async def after_stop(connection: Connection, routine_id: str, task_ids: list[str]) -> None:
    """Once a stop of the routine has committed (`routine_automation.stop_tree`): its custom
    webhook routes go, its admitted event work is fenced and its stopped runs `task_ids` are
    interrupted."""
    from atlas.integrations.custom_webhooks import remove_routine

    remove_routine(routine_id)
    event_choices.fence(
        connection.agent, connection.database, routine_id, connection.accounts.clock().timestamp()
    )
    await _interrupt_tasks(connection, task_ids)


async def delete(
    connection: Connection, params: RoutineActionParams, *, keeping: Collection[str] = ()
) -> RoutineActionResult:
    """Hide the definition for Undo while canceling its occurrences and derived work, but the
    tasks in `keeping`: a run ending its own routine finishes."""
    cleaned_note = params.stop_note.strip() if params.stop_note else None
    with transaction(connection.database):
        changed = connection.database.execute(
            "UPDATE routines SET deleted=1,stop_reason=?,stop_note=?,revision=revision+1 "
            "WHERE id=?",
            (params.stop_reason, cleaned_note or None, params.routine_id),
        ).rowcount
        github_events.closes_ended(
            connection.database, params.routine_id, now=connection.accounts.clock().timestamp()
        )
    if changed:
        event_choices.fence(
            connection.agent,
            connection.database,
            params.routine_id,
            connection.accounts.clock().timestamp(),
            keeping=keeping,
        )
        await _stop_runs(connection, params.routine_id, keeping=keeping)
        with transaction(connection.database):
            derived_ids = routine_automation.stop_children(
                connection.database, params.routine_id, connection.accounts.clock().timestamp()
            )
            derived_ids.extend(
                routine_automation.stop_occurrences(
                    connection.database,
                    params.routine_id,
                    connection.accounts.clock().timestamp(),
                    keeping=keeping,
                )
            )
        await _interrupt_tasks(connection, derived_ids)
        teammate_routines.notify_routine_changed(connection, connection.database, params.routine_id)
    return RoutineActionResult(accepted=bool(changed))


async def restore(connection: Connection, params: RoutineActionParams) -> RoutineActionResult:
    with transaction(connection.database):
        changed = connection.database.execute(
            "UPDATE routines SET deleted=0,stop_reason=NULL,stop_note=NULL,revision=revision+1 "
            "WHERE id=?",
            (params.routine_id,),
        ).rowcount
    if changed:
        teammate_routines.notify_routine_changed(connection, connection.database, params.routine_id)
    return RoutineActionResult(accepted=bool(changed))


def at_its_moment(written: JsonObject) -> JsonObject:
    """A routine as the model wrote it, its `timezone` by its current name and a one-off's local
    `at` and end date (`ends_at`) made moments in that zone: the model does no clock arithmetic.
    The user's own zone named is no place named, so a model echoing the zone it was shown never
    pins a routine (it keeps the user's either way until they travel). ValueError for a zone or
    time that can't be read."""
    named, local, ends = written.get("timezone"), written.get("at"), written.get("ends_at")
    zone = clock_zone(named if isinstance(named, str) else None)
    pinned = isinstance(named, str) and zone != clock_zone(None)
    return {
        **written,
        **({"timezone": zone if pinned else None} if "timezone" in written else {}),
        **({"at": one_off_at(local, zone)} if isinstance(local, str) else {}),
        **({"ends_at": one_off_at(ends, zone)} if isinstance(ends, str) else {}),
    }


async def read(connection: Connection, params: RoutineReadParams) -> RoutineReadResult:
    """The sentence read as a draft routine; with `routine_id`, as the change to that saved
    routine, whose instruction the reading starts from (the app shows the user only its
    description)."""
    editing = None
    if params.routine_id is not None:
        saved = routines.find(connection.database, params.routine_id)
        if saved is None or saved.deleted:
            raise RpcError(RpcErrorCode.INVALID_PARAMS, "That routine no longer exists.")
        editing = {
            "name": saved.name,
            "instruction": saved.instruction,
            "description": saved.description,
        }
    try:
        skill = instructions_of(WRITING_ROUTINES)
        reading = at_its_moment(
            await connection.agent.read_routine(params.sentence, skill, editing=editing)
        )
        result = read_trigger(reading, connection.accounts.clock().timestamp())
        result.problem = result.problem or routine_needs.not_connected(
            connection.database, reading.get("needs")
        )
        if result.trigger is None and result.problem is None:
            result.problem = "Say when this routine should run."
        return result
    except (ModelError, ValidationError, ValueError, OSError, ZoneInfoNotFoundError) as error:
        raise RpcError(RpcErrorCode.UNAVAILABLE, str(error)) from error


async def _stop_runs(
    connection: Connection,
    routine_id: str,
    *,
    unstarted_only: bool = False,
    cancel_derived: bool = True,
    keeping: Collection[str] = (),
) -> None:
    stopped = _stopped_runs(
        connection,
        routine_id,
        unstarted_only=unstarted_only,
        cancel_derived=cancel_derived,
        keeping=keeping,
    )
    await _revoked(connection, stopped)


def _stopped_runs(
    connection: Connection,
    routine_id: str,
    *,
    unstarted_only: bool,
    cancel_derived: bool,
    keeping: Collection[str],
) -> list[tasks.Task]:
    now = connection.accounts.clock().timestamp()
    stopped: list[tasks.Task] = []
    with transaction(connection.database):
        for task in routines.unfinished(connection.database, routine_id):
            if task.id in keeping:
                continue
            if unstarted_only and (task.status == "running" or task.iterations > 0):
                continue
            if (
                unstarted_only
                and connection.database.execute(
                    "SELECT 1 FROM proactive_observations WHERE task_id=?", (task.id,)
                ).fetchone()
            ):
                continue
            ids = tasks.stop(connection.database, task.id, now=now, cancel_routines=cancel_derived)
            connection.agent.stop_descendants(task.id)
            stopped.extend(
                found for task_id in ids if (found := tasks.find(connection.database, task_id))
            )
    return stopped


async def _revoked(connection: Connection, stopped: list[tasks.Task]) -> None:
    computer = connection.accounts.cloud_computer
    if computer is not None:
        for task in stopped:
            with suppress(CloudComputerError):
                await computer.revoke_task(
                    Asker(task.session_id, task.trigger, task.id, task.epoch)
                )


async def _interrupt_tasks(connection: Connection, ids: list[str]) -> None:
    for identity in ids:
        connection.agent.stop_descendants(identity)
        task = tasks.find(connection.database, identity)
        if task and (computer := connection.accounts.cloud_computer):
            with suppress(CloudComputerError):
                await computer.revoke_task(
                    Asker(task.session_id, task.trigger, task.id, task.epoch)
                )


async def ingest(connection: Connection, params: EventIngestParams) -> RoutineRunResult:
    routine = routines.find(connection.database, params.routine_id)
    if routine is None:
        raise RpcError(RpcErrorCode.INVALID_PARAMS, "That standing routine no longer exists.")
    if routine.id in {"brief:" + k for k in SKILLS}:
        raise RpcError(
            RpcErrorCode.INVALID_PARAMS,
            "Brief routines use their built-in triggers; request an edition with brief.generate.",
        )
    now = connection.accounts.clock().timestamp()
    opts = routine_dispatch.EnqueueOptions(
        occurrence="event:" + params.event_id, payload=params.payload
    )
    enqueued = routine_dispatch.enqueue(connection.agent, connection.database, routine, now, opts)
    return RoutineRunResult.model_validate(enqueued, from_attributes=True)
