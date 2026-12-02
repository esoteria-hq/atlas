"""The user's answer on a sign-in card a run ended on (a Secure Form, a saved login's ask for a new
website) carries its work on: in a chat the run resumes with the user's words shown and the
outcome as the model's words; Atlas's own work takes the outcome as its next direction and
message, and continues."""

from __future__ import annotations

import sqlite3
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING

from atlas.api.task_admission import resume_answer
from atlas.store import execution_cards, task_directions, tasks
from atlas.store.db import transaction
from atlas.store.sessions import Message, add_message

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


def waiting_on(
    database: sqlite3.Connection, task_id: str | None, tool_call_id: str
) -> tasks.Task | None:
    """The task waiting on the card the step `tool_call_id` raised: still waiting on the answer,
    and its latest step that one."""
    task = tasks.find(database, task_id) if task_id else None
    if (
        task is None
        or task.status != "waiting"
        or task.wait_reason != "answer"
        or task.stop_requested
        or task.superseded
    ):
        return None
    latest = database.execute(
        "SELECT call_id FROM task_steps WHERE task_id=? AND status='completed' "
        "ORDER BY rowid DESC LIMIT 1",
        (task.id,),
    ).fetchone()
    return task if latest and latest[0] == tool_call_id else None


def carry_on(
    connection: RpcConnection,
    session_id: str,
    task: tasks.Task,
    tool_call_id: str,
    shown: str,
    told: str,
    now: float,
    done: Callable[[], None] = lambda: None,
) -> None:
    """Carry the work on with the user's answer on the card the step `tool_call_id` raised: a
    chat's run resumes with `shown` as their message and the model told `told`; Atlas's own work
    takes `told` as its next direction. Only while the work still waits on that card
    (`waiting_on`, read again here, since an answer may finish after awaits): one the user stopped,
    or carried on with their message meanwhile, takes nothing. `done` runs once the answer can no
    longer be read: the run it started ended, or it wasn't taken."""
    database = connection.database
    if waiting_on(database, task.id, tool_call_id) is None:
        done()
        return
    in_chat = (
        task.parent_id is None
        and task.trigger == "chat"
        and execution_cards.owning_card(database, task.id) is None
    )
    session = connection.sessions.open(session_id)
    if in_chat and not session.running:
        with transaction(database):
            claimed = resume_answer(connection, session_id)
            if claimed is None:
                done()
                return
            run = connection.agent.run(
                session_id,
                shown,
                trigger="chat",
                toolset=task.toolset,
                resume_task=claimed,
                answer_text=shown,
                model_text=told,
            )
        session.start_run(shown, run)
        connection.loops.one_offs.spawn("answer_after_run", _once_done(done, session.wait_run()))
        return
    with transaction(database):
        task_directions.add_authority(database, tasks.root(database, task).id, told, now=now)
        add_message(
            database,
            task.session_id,
            Message("user", shown, api_content=told),
            now=now,
            task_id=task.id,
        )
        if not tasks.continue_task(database, task.id, now=now):
            done()


async def _once_done(done: Callable[[], None], run: Awaitable[None]) -> None:
    """Call `done` once `run` ends, whatever it did."""
    try:
        await run
    finally:
        done()
