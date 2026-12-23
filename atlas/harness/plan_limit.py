"""A run's turn that met the usage limit of the user's own plan or free tier: it waits, and goes on
once the plan resets or the user says so (docs/adr/2026-12-23-a-chat-waits-out-a-limit.md)."""

import sqlite3
from typing import TYPE_CHECKING

from atlas.config_supplies import at_plan_limit
from atlas.harness.events import MessageComplete
from atlas.harness.who_answers import PLAN_LABEL
from atlas.store import plan_limit_waits, sessions, subscription_waterfall, tasks
from atlas.store.plan_limit_waits import PlanLimit
from atlas.store.usage import Usage

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext


def waits(run: "RunContext", total: Usage, met: PlanLimit) -> MessageComplete | None:
    """The run's ending when its task now waits on `met`: a yield it carries on from, nothing it did
    lost or done again. None when the turn ends saying so instead: a Compose press, a question asked
    on a page or in a meeting, which show no card, or a task that no longer owns its run."""
    task, of = run.tool_context.run_state.task, run.tool_context.run
    if task is None or of.in_compose:
        return None
    met = _first_back(run.connection, met, run.now())
    if task.trigger == "chat" and of.users_words:
        shown = sessions.in_chats(run.connection, [task.session_id])
        waiting = bool(shown) and chat_waits(run.connection, task, met, now=run.now())
    else:
        waiting = plan_limit_waits.wait(
            run.connection, task, met, now=run.now(), goes_on="about_then"
        )
    return MessageComplete("yielded", "", usage=total, retry_after=run.now()) if waiting else None


def _first_back(connection: sqlite3.Connection, met: PlanLimit, now: float) -> PlanLimit:
    """The limit to wait out: where Atlas may switch, no plan of the user's has room when a run gets
    here, so it is whichever is back first, not the last one tried. One that never said when may be
    back before that, so it is asked again once its cooldown is over."""
    if met.plan not in PLAN_LABEL.values() or at_plan_limit() != "switch":
        return met
    limited = [
        each
        for name, each in subscription_waterfall.active_cooldowns(connection, now=now).items()
        if subscription_waterfall.subscription_for(connection, name) is not None
    ]
    dated = [each for each in limited if each.resets_at is not None]
    if not dated:
        return met
    first = min(dated, key=lambda each: each.effective_reset())
    undated = [each.effective_reset() for each in limited if each.resets_at is None]
    ask_again_at = min(undated, default=None)
    return PlanLimit(PLAN_LABEL[first.name], met.said, first.resets_at, ask_again_at)


def chat_waits(
    connection: sqlite3.Connection, task: tasks.Task, met: PlanLimit, *, now: float
) -> bool:
    """Leave a chat's own turn waiting on `met`. It goes on by itself as soon as the plan resets,
    unless the user wants to be asked or the plan never said when."""
    by_itself = met.resets_at is not None and at_plan_limit() != "ask"
    goes_on = "at_once" if by_itself else "once_told"
    return plan_limit_waits.wait(connection, task, met, now=now, goes_on=goes_on)
