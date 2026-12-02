"""How a run's end leaves its task: finished, waiting on the user or its helpers, or yielded for
its next quantum, a busy provider or the engine's restart (a restart yield). A chat or Compose
turn whose reply reached the user ends with its cards still waiting: each yes runs its stored
action without the model, which hears the outcome with the user's next message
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
    with end_turn waits on nothing), a sign-in, or what it waited on before. A call that put up a
    Connect card waits on the user's answer to it, whichever tool made it (`missing_app`)."""
    return "answer" if connect_card else waits_on(name, arguments) or waiting


def lost(
    connection: sqlite3.Connection, task: tasks.Task, control: RunControl, *, now: float
) -> bool:
    """Whether the run no longer owns `task`, telling `control` how to end when it doesn't. A run
    whose lease only ran out (the engine stalled past it, and nobody took the task or stopped it)
    gives the task back ready as a restart does, so it is taken up again where it stopped; any
    other loss stops the run."""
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
    on. A restart yield after the run asked the user something (`waiting`) leaves the task waiting
    on that, as a finished run would; otherwise the task is ready for the next engine. A run that
    parked behind other work on an Open item (`parked`) ends the same way: ready, for pickup to
    hold until that work ends."""
    if event.restarting or event.parked:
        if waiting:
            finished(connection, task, replace(event, status="interrupted"), waiting, now=now)
        else:
            tasks.requeue(connection, task, now=now)
        return MessageComplete("yielded", "", usage=event.usage)
    if event.retry_after is not None:
        with transaction(connection):
            connection.execute(
                "UPDATE tasks SET status='waiting',owner=NULL,lease_until=0 "
                "WHERE id=? AND owner=? AND epoch=? AND stop_requested=0",
                (task.id, task.owner, task.epoch),
            )
        return MessageComplete("yielded", "", usage=event.usage)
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
) -> None:
    """Leave the task as a run that ended "complete", "error" or "interrupted" says: waiting on
    what the run asked (`waiting`), its approval cards or its Subagents, else completed, failed
    or stopped. A sealed run that would be left stuck (its loop guard stalled it, say) ends
    failed: nobody can carry it on. A chat turn that answered waits only on a card whose yes
    carries its work on (`action_reviews.carries_on_waiting`). Nothing changes once another
    execution owns the task."""
    if not tasks.same_execution(connection, task):
        return
    children = [child for child in tasks.children(connection, task.id) if not child.superseded]
    answered = event.status == "complete" and action_reviews.answers_in_chat(task)
    cards_wait = action_reviews.waiting(connection, task.id)
    # A question the run asked (or a sign-in, a Connect card) is what the work waits on: its
    # approval cards wait on their own, and an approval wait would hide the question.
    if waiting is None and (
        action_reviews.carries_on_waiting(connection, task.id) if answered else cards_wait
    ):
        waiting = "approval"
    if not waiting and subagent_reports.unreported_subagents(connection, task.id):
        waiting = "children"
    # Only a run that answered waits on its background commands and coding jobs: one that failed
    # or was cut short stays failed or stopped, never revived by their news. A job's end also
    # wakes a task waiting on its commands (`coding_jobs.wake`).
    if not waiting and event.status == "complete":
        if background_commands.awaited(connection, task.id):
            waiting = background_commands.WAIT
        elif coding_jobs.awaited(connection, task.id):
            waiting = coding_jobs.WAIT
    subagent_reports.reported_batch(connection, task.id)
    state = (
        "waiting"
        if waiting
        else {"complete": "completed", "error": "failed", "interrupted": "stopped"}[event.status]
    )
    current = tasks.find(connection, task.id)
    # A wait the task already had stands over how the run ended, but a run marked to stop at its
    # next turn that answered in this one: it has no next turn, its work is done, and the mark
    # goes with it.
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
    tasks.finish(
        connection,
        task,
        cast(tasks.TaskStatus, state),
        now=now,
        result=event.text or (event.error or ""),
        wait_reason=waiting,
    )
    if state == "stopped":
        tasks.stop(connection, task.id, now=now)
    elif state == "completed" and cards_wait:
        # The turn is over, but its cards still need the user's yes: say so, as a wait would.
        notifications.tell(connection, task.id, "approval", now)


def _nobody_continues(task: tasks.Task) -> bool:
    """Whether `task` is a sealed run's own (a Rolodex reading, the tidy-up, the Coordinator's,
    financial research): it shows in no list of tasks, so no one can press the Continue or Try
    again a stuck wait needs, and it ends failed instead
    (docs/adr/2026-11-16-a-run-nobody-can-continue-ends-instead-of-waiting.md)."""
    return run_kind.kind_of(
        task.toolset, task.subagent_type, subagent=task.parent_id is not None
    ).sealed
