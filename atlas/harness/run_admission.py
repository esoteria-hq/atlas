"""Whether a run `Agent.run` admits starts at once or is queued ready for Task recovery to start
later, and what its chat is told then: any run while Forget everything runs (`forget_hold`,
docs/adr/2026-11-09-forget-everything-holds-new-work.md), and a new top-level one when the work
running is at its limit, failed instead when the queue is full too."""

import sqlite3
from collections.abc import AsyncIterator
from typing import Literal

from atlas.config import execution_policy
from atlas.harness.events import MessageComplete, RunEvent
from atlas.store import forget_hold, task_counts, tasks
from atlas.store.db import transaction

# Why a run was queued instead of started, and the ending its chat is told.
type NotStarted = Literal["forgetting", "queued", "full"]
NOT_STARTED: dict[NotStarted, MessageComplete] = {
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
    """Why `task`'s run doesn't start now, with the task left ready (or failed, when the queue is
    full) in the same transaction; None when it starts. Its chat is told `NOT_STARTED[why]`."""
    forgetting = not forget_hold.free()
    if not forgetting and (
        resumed
        or task.parent_id is not None
        or task_counts.running(connection, now=now, excluding=task.id)
        < execution_policy().active_tasks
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
    """The chat's earlier messages Forget everything holds before they began, stopped as the
    user's new one `task` comes while it runs: its run reads the whole chat, theirs included, or
    asks again in place of one (Ask it again), so each would run once more after it for a message
    already answered or gone. Their ids. Outside Forget everything nothing is stopped: a message
    queued for a free place runs as it always has."""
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
