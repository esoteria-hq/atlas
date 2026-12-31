"""The chat told where another AI takes over in it (`store.ai_changes`): once, just before the first
thing the new one says or does."""

import sqlite3
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import TYPE_CHECKING

from atlas.harness.events import (
    AiChanged,
    MessageComplete,
    MessageDelta,
    MessageSentDelta,
    RunEvent,
    ToolStart,
)
from atlas.model_providers import provider
from atlas.store import (
    ai_changes,
    model_keys,
    plan_limit_waits,
    sessions,
    subscription_waterfall,
    tasks,
)
from atlas.store.model_keys import SubscriptionName

if TYPE_CHECKING:
    from atlas.harness.loop import RunContext

PLAN_LABEL: dict[SubscriptionName, str] = {"claude": "Claude", "chatgpt": "ChatGPT"}


@dataclass(frozen=True)
class Answering:
    """The AI a turn runs on, from `since` on, as the user knows it, and whose place it takes if
    that one was asked first."""

    ai: str
    since: float
    instead_of: str | None = None


async def noted(
    events: AsyncGenerator[RunEvent],
    connection: sqlite3.Connection,
    task: tasks.Task | None,
    by: Answering,
) -> AsyncGenerator[RunEvent]:
    """`events`, which `by` makes, with the change it is when another AI answered the user last. A
    run that isn't the user's own turn in a chat, or that says and does nothing, notes none."""
    if task is None or not _users_own(connection, task):
        async with aclosing(events) as stream:
            async for event in stream:
                yield event
        return
    after, silent = ai_changes.newest_message(connection, task.session_id), True
    async with aclosing(events) as stream:
        async for event in stream:
            if silent and _answers(event):
                silent = False
                met = plan_limit_waits.met_in(connection, task.session_id, now=by.since)
                answer = ai_changes.Answer(
                    after,
                    by.ai,
                    by.instead_of or next(iter(met), None),
                    {**met, **_plans_used_up(connection, by.since)},
                )
                change = ai_changes.answered(connection, task.session_id, answer)
                if change is not None:
                    yield AiChanged(change)
            yield event


def _users_own(connection: sqlite3.Connection, task: tasks.Task) -> bool:
    return (
        task.trigger == "chat"
        and task.parent_id is None
        and not sessions.started_by_atlas(connection, task.message_id)
    )


def _answers(event: RunEvent) -> bool:
    """Whether it is something said or done; an answer that never streamed is its run's ending."""
    if isinstance(event, MessageComplete):
        return event.status == "complete" and bool(event.text)
    return isinstance(event, MessageDelta | MessageSentDelta | ToolStart)


def on_a_key(run: "RunContext", events: AsyncGenerator[RunEvent]) -> AsyncGenerator[RunEvent]:
    """A run off the user's plans: on their own key, or on Atlas's own model."""
    by = Answering(key_name(run.connection), run.now())
    return noted(events, run.connection, run.tool_context.run_state.task, by)


def key_name(connection: sqlite3.Connection) -> str:
    own = model_keys.saved(connection)
    chosen = provider(own.provider) if own is not None else None
    return f"your {chosen.shown} key" if chosen is not None else "Atlas's own AI"


def _plans_used_up(connection: sqlite3.Connection, now: float) -> dict[str, float | None]:
    cooldowns = subscription_waterfall.active_cooldowns(connection, now=now)
    return {PLAN_LABEL[name]: each.resets_at for name, each in cooldowns.items()}
