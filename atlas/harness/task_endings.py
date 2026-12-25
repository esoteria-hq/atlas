"""How a run's end leaves its task: finished, waiting on the user or its helpers, or yielded for its
next quantum, a busy provider or the engine's restart (a restart yield)
(docs/adr/2026-10-09-proposing-never-blocks-a-run.md)."""

import sqlite3
from dataclasses import replace
from typing import cast

from atlas.harness.control import RunControl
from atlas.harness.events import MessageComplete
from atlas.store import (
    action_reviews,
    background_commands,
    checkpoints,
    coding_jobs,
    notifications,
    run_kind,
    step_reconciliation,
    subagent_reports,
    task_states,
    task_suspension,
    tasks,
    waits,
)
from atlas.store.db import transaction
from atlas.store.sessions import JsonObject
from atlas.tools.registry import waits_on


def waits_on_the_user(
    name: str, arguments: JsonObject, waiting: waits.Wait | None, *, connect_card: bool
) -> waits.Wait | None:
    """What the task waits on once a call that ended the run worked, as its tool declares
    (`register(waits_on=...)`): an answer to a question (a SendToUser widget among them; a message
    with end_turn waits on nothing), a sign-in, or what it waited on before."""
    return "answer" if connect_card else waits_on(name, arguments) or waiting


def lost(
    connection: sqlite3.Connection, task: tasks.Task, control: RunControl, *, now: float
) -> bool:
    """Whether the run no longer owns `task`, telling `control` how to end when it doesn't."""
    if tasks.owned(connection, task, now=now):
        return False
    if tasks.owned(connection, task):
        control.yield_for_restart()
    else:
        control.stop()
    return True


def yielded(
    connection: sqlite3.Connection,
    task: tasks.Task,
    event: MessageComplete,
    waiting: waits.Wait | None,
    *,
    now: float,
) -> MessageComplete:
    """Leave the task as a run that ended "yielded" (`event`) says, and the event the wire sends:
    "yielded" with no text, or "interrupted" or "error" when the task couldn't be left to carry
    on."""
    if event.restarting or event.parked:
        if waiting:
            finished(connection, task, replace(event, status="interrupted"), waiting, now=now)
        else:
            tasks.requeue(connection, task, now=now)
        return MessageComplete("yielded", "", usage=event.usage)
    if event.retry_after is not None:
        with transaction(connection):
            task_states.yield_to_waiting(connection, task.id, task.owner, task.epoch)
        left = tasks.find(connection, task.id)
        held = left is not None and left.wait_reason == waits.PLAN_LIMIT
        return MessageComplete("yielded", "", usage=event.usage, model_held=held)
    if checkpoints.save_and_yield(
        connection, task, event.text, event.instruction_revision, now=now
    ):
        return MessageComplete("yielded", "", usage=event.usage)
    current = tasks.find(connection, task.id)
    if not current or not tasks.same_execution(connection, task):
        return MessageComplete("interrupted", "", usage=event.usage)
    if current.stop_requested:
        tasks.finish(connection, task, "stopped", now=now)
        tasks.stop(connection, task.id, now=now)
        return MessageComplete("interrupted", "", usage=event.usage)
    kept = current.wait_reason
    reason: waits.Wait = (
        kept
        if waits.declared(kept)
        else "reconciliation"
        if step_reconciliation.has_uncertain_steps(connection, task.id)
        else "checkpoint"
    )
    problem = "Atlas kept this work but couldn't pick it up where it left off."
    tasks.finish(connection, task, "waiting", now=now, wait_reason=reason, result=problem)
    return MessageComplete("error", "", problem, usage=event.usage)


def finished(
    connection: sqlite3.Connection,
    task: tasks.Task,
    event: MessageComplete,
    waiting: waits.Wait | None,
    *,
    now: float,
) -> MessageComplete:
    """Leave the task as a run that ended "complete", "error" or "interrupted" says: waiting on what
    the run asked (`waiting`), its approval cards or its Subagents, else completed, failed or
    stopped. An error after the run's lease expired (such as computer sleep) requeues non-compose
    work instead of failing it. Nothing changes once another execution owns the task."""
    if not tasks.same_execution(connection, task):
        return event
    children = [child for child in tasks.children(connection, task.id) if not child.superseded]
    cards_wait = action_reviews.waiting(connection, task.id)
    waiting = _waits_on(connection, task, event, waiting, cards_wait=cards_wait)
    subagent_reports.reported_batch(connection, task.id)
    state = (
        "waiting"
        if waiting
        else {"complete": "completed", "error": "failed", "interrupted": "stopped"}[event.status]
    )
    current = tasks.find(connection, task.id)
    kept = current.wait_reason if current else None
    done_when_marked = state == "completed" and task_suspension.stops_at_its_turn(connection, task)
    if waits.need(kept) == "stuck" and _nobody_continues(task):
        state, waiting = "failed", None
    elif waits.declared(kept) and kept in waits.KEPT_OVER_A_RUN_END and not done_when_marked:
        state, waiting = "waiting", kept
    if current and current.stop_requested:
        state, waiting = "stopped", None
    elif state == "completed" and any(child.status == "failed" for child in children):
        state = "failed"
    if (
        state == "failed"
        and event.status == "error"
        and task.trigger != "compose"
        and not waits.declared(kept)
        and tasks.owned(connection, task)
        and not tasks.owned(connection, task, now=now)
    ):
        if tasks.requeue(connection, task, now=now):
            return MessageComplete("yielded", "", usage=event.usage)
        return MessageComplete("interrupted", "", usage=event.usage)
    result = event.error or event.text if state == "failed" else event.text or (event.error or "")
    tasks.finish(
        connection,
        task,
        cast(tasks.TaskStatus, state),
        now=now,
        result=result,
        wait_reason=waiting,
    )
    if state == "stopped":
        tasks.stop(connection, task.id, now=now)
    elif state == "completed" and cards_wait:
        notifications.tell(connection, task.id, "approval", now)
    return event


def _waits_on(
    connection: sqlite3.Connection,
    task: tasks.Task,
    event: MessageComplete,
    asked: waits.Wait | None,
    *,
    cards_wait: bool,
) -> waits.Wait | None:
    if asked is not None:
        return asked
    answered = event.status == "complete" and action_reviews.answers_in_chat(task)
    if action_reviews.carries_on_waiting(connection, task.id) if answered else cards_wait:
        return "approval"
    if subagent_reports.unreported_subagents(connection, task.id):
        return "children"
    if event.status != "complete":
        return None
    if background_commands.awaited(connection, task.id):
        return background_commands.WAIT
    if coding_jobs.awaited(connection, task.id):
        return coding_jobs.WAIT
    return None


def _nobody_continues(task: tasks.Task) -> bool:
    """Nobody can continue a sealed run, so it ends failed instead of waiting
    (docs/adr/2026-11-16-a-run-nobody-can-continue-ends-instead-of-waiting.md)."""
    return run_kind.kind_of(
        task.toolset, task.subagent_type, subagent=task.parent_id is not None
    ).sealed
