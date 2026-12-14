"""Whether a run starts at once or is queued for Task recovery to start later
(docs/adr/2026-11-09-forget-everything-holds-new-work.md)."""

import sqlite3
from collections.abc import AsyncIterator
from typing import Literal

from atlas import host_load
from atlas.config import execution_policy
from atlas.harness.events import MessageComplete, RunEvent
from atlas.store import emergency_stop, forget_hold, task_counts, tasks
from atlas.store.db import transaction

type NotStarted = Literal["emergency_stopped", "forgetting", "queued", "full"]
NOT_STARTED: dict[NotStarted, MessageComplete] = {
    "emergency_stopped": MessageComplete(
        "error",
        "Emergency stop is active. Release the emergency stop before starting new work.",
    ),
    "forgetting": MessageComplete(
        "complete", "Atlas will start on this once Forget everything has finished."
    ),
    "queued": MessageComplete(
        "complete", "Task queued. Atlas will continue when a worker is available."
    ),
    "full": MessageComplete("error", "Task queue is full. Try again after another task finishes."),
}


def not_started(
    connection: sqlite3.Connection, task: tasks.Task, *, now: float, resumed: bool
) -> NotStarted | None:
    """Why `task`'s run doesn't start now, leaving the task ready (or failed when the queue is full,
    or stopped when emergency stop is active) in the same transaction; None when it starts."""
    if emergency_stop.is_active(connection):
        with transaction(connection):
            tasks.stop(connection, task.id, now=now, cancel_routines=False)
        return "emergency_stopped"
    forgetting = not forget_hold.free()
    active_tasks = execution_policy().active_tasks
    running_total = task_counts.running(connection, now=now, excluding=task.id)
    human = (
        task_counts.is_human_priority(connection, task.id)
        if host_load.HUMAN_WAKE_PRIORITY_ENABLED
        else (task.parent_id is None and task.trigger in host_load.INTERACTIVE_TRIGGERS)
    )
    human_subagent = task.parent_id is not None and (
        not host_load.HUMAN_WAKE_PRIORITY_ENABLED
        or task_counts.root_is_human_priority(connection, task.parent_id)
    )
    background_blocked = (
        not human
        and not human_subagent
        and host_load.background_held(
            running_total,
            task_counts.running(connection, now=now, excluding=task.id, background=True),
            active_tasks,
        )
    )
    burst_slot = (
        running_total >= active_tasks
        and human
        and host_load.human_wake_burst_allowed(
            running_total,
            task_counts.running_human_priority(connection, now=now, excluding=task.id),
            active_tasks,
        )
    )
    if not forgetting and (
        resumed
        or human_subagent
        or burst_slot
        or (running_total < active_tasks and not background_blocked)
    ):
        return None
    with transaction(connection):
        why: NotStarted = (
            "forgetting"
            if forgetting
            else "full"
            if task_counts.ready(connection) >= execution_policy().queued_tasks
            else "queued"
        )
        if why == "full":
            tasks.finish(connection, task, "failed", now=now, result=NOT_STARTED[why].text)
        else:
            connection.execute(
                "UPDATE tasks SET status='ready',owner=NULL,lease_until=0 WHERE id=?", (task.id,)
            )
    return why


def held(task: tasks.Task) -> bool:
    """Whether Forget everything holds the ready task back: nothing of it runs until it ends."""
    return task.status == "ready" and not forget_hold.free()


def replaced(connection: sqlite3.Connection, task: tasks.Task, *, now: float) -> list[str]:
    """The chat's earlier messages Forget everything holds before they began, stopped as the user's
    new one `task` comes while it runs: its run reads the whole chat, theirs included, or asks again
    in place of one (Ask it again), so each would run once more after it for a message already
    answered or gone."""
    if forget_hold.free():
        return []
    waiting = [
        row[0]
        for row in connection.execute(
            "SELECT id FROM tasks WHERE session_id=? AND id<>? AND parent_id IS NULL "
            "AND trigger=? AND status='ready' AND iterations=0",
            (task.session_id, task.id, task.trigger),
        )
    ]
    for each in waiting:
        tasks.stop(connection, each, now=now, cancel_routines=False)
    return waiting


async def told(why: NotStarted) -> AsyncIterator[RunEvent]:
    """A run that didn't start: its events, its ending alone."""
    yield NOT_STARTED[why]
