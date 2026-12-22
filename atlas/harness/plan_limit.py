"""A run's turn that met the usage limit of the user's own plan or free tier: it waits, and goes on
once the plan resets or the user says so (docs/adr/2026-12-23-a-chat-waits-out-a-limit.md)."""

import sqlite3
from typing import TYPE_CHECKING

from atlas.config_plan_limit import at_plan_limit
from atlas.harness.events import MessageComplete
from atlas.store import plan_limit_waits, tasks
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def waits(run: "RunContext", total: Usage, met: PlanLimit) -> MessageComplete | None:
    """The run's ending when its task now waits on `met`: a yield it carries on from, nothing it did
    lost or done again. None when the turn ends saying so instead: a Compose press, a question asked
    outside a chat, or a task that no longer owns its run."""
    task, of = run.tool_context.run_state.task, run.tool_context.run
    if task is None or of.in_compose:
        return None
    if task.trigger == "chat" and of.users_words:
        waiting = of.in_chat and chat_waits(run.connection, task, met, now=run.now())
    else:
        waiting = plan_limit_waits.wait(run.connection, task, met, now=run.now(), by_itself=True)
    return MessageComplete("yielded", "", usage=total, retry_after=run.now()) if waiting else None


def chat_waits(
    connection: sqlite3.Connection, task: tasks.Task, met: PlanLimit, *, now: float
) -> bool:
    """Leave a chat's own turn waiting on `met`. It goes on by itself once the plan resets, unless
    the user wants to be asked or the plan never said when."""
    by_itself = met.resets_at is not None and at_plan_limit() != "ask"
    return plan_limit_waits.wait(connection, task, met, now=now, by_itself=by_itself)
