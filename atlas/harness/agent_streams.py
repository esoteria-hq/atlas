"""Small stream and task-lookup helpers split from `agent.py`."""

import sqlite3
from collections.abc import AsyncIterator, Awaitable, Callable

from atlas.harness.events import MessageDelta, MessageSentDelta, RunEvent, Thinking
from atlas.harness.prompt import Trigger
from atlas.harness.titles import Titler
from atlas.store import connect_cards, model_setup_cards, tasks
from atlas.store.db import subscribe

_DELTA_EVENTS = (MessageDelta, MessageSentDelta, Thinking)


def execution_watch(
    connection: sqlite3.Connection, task: tasks.Task
) -> tuple[Callable[[RunEvent], bool], Callable[[], None]]:
    """Watch whether `task` still holds the active execution while events stream."""
    writes: set[int] = {1}
    last_changes, same = -1, True

    def check(event: RunEvent) -> bool:
        nonlocal last_changes, same
        changes = connection.total_changes
        if writes or changes != last_changes or not isinstance(event, _DELTA_EVENTS):
            writes.clear()
            last_changes, same = changes, tasks.same_execution(connection, task)
        return same

    return check, subscribe(connection, lambda: writes.add(1))


def asked_card(connection: sqlite3.Connection, session_id: str, call_id: str) -> bool:
    """Whether `call_id` in `session_id` left a connect or model-setup card."""
    return (
        connect_cards.of_call(connection, session_id, call_id) is not None
        or model_setup_cards.of_call(connection, session_id, call_id) is not None
    )


def _parent_still_running(connection: sqlite3.Connection, task: tasks.Task) -> bool:
    """Whether a computerUse child still has a running ancestor."""
    current = task
    while current.subagent_type == "computerUse" and current.parent_id:
        parent = tasks.find(connection, current.parent_id)
        if parent is None or parent.status == "running":
            return parent is not None
        current = parent
    return False


def titled(
    titler: Titler,
    session_id: str,
    events: AsyncIterator[RunEvent],
    trigger: Trigger,
    *,
    new_task: bool,
) -> AsyncIterator[RunEvent]:
    """The run's events, with the titler told a chat began or goes on; Compose has no title."""
    if trigger == "compose":
        return events
    if new_task:
        return _titling_first(titler, session_id, events)
    titler.chat_goes_on(session_id)
    return events


async def _titling_first(
    titler: Titler, session_id: str, events: AsyncIterator[RunEvent]
) -> AsyncIterator[RunEvent]:
    """Notify the titler as the first turn's stream starts, then forward events unchanged."""
    titler.rep_message_saved(session_id)
    async for event in events:
        yield event


async def then_after_run(
    connection: sqlite3.Connection,
    task: tasks.Task,
    events: AsyncIterator[RunEvent],
    after_run: Callable[[str], Awaitable[None]] | None,
) -> AsyncIterator[RunEvent]:
    """Yield every event from `events`, then call `after_run` once no parent still runs."""
    try:
        async for event in events:
            yield event
    finally:
        if after_run is not None and not _parent_still_running(connection, task):
            await after_run(tasks.browser_owner(connection, task).session_id)
