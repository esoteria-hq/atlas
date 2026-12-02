"""Admit new chat messages and resume tasks under the user's direction."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from atlas.api import chat_approvals, question_notes
from atlas.api.approval_cards import ApprovalDesk
from atlas.api.contracts.rpc import RpcErrorCode
from atlas.api.rpc_errors import RpcError
from atlas.api.task_methods import TaskConnection
from atlas.store import checkpoints, tasks, waits
from atlas.store.db import transaction


def refuse_if_paused(task: tasks.Task | None) -> None:
    """Raise SESSION_BUSY when `task` waits on something no new message resolves (a resource,
    a recovery, "Did this go through?"), so the message is refused before it changes anything."""
    if (
        task is not None
        and task.status == "waiting"
        and task.wait_reason not in waits.TAKES_A_MESSAGE
    ):
        raise RpcError(
            RpcErrorCode.SESSION_BUSY,
            "This task is paused. Resolve its resource or recovery wait before continuing.",
        )


@dataclass(frozen=True)
class Intake:
    """What a new message in a chat does before its run (`take_in_message`): the task it carries
    on, if any, and Atlas's note when it came while Atlas's question waited."""

    carries_on: tasks.Task | None
    instead: str | None


def take_in_message(
    database: sqlite3.Connection,
    desk: ApprovalDesk,
    session_id: str,
    *,
    owner: str,
    now: Callable[[], datetime],
    close_forms: Callable[[], str | None] = lambda: None,
) -> Intake:
    """The steps every new message in a chat takes before its run, a typed one or Teach's: refused
    (SESSION_BUSY) when its task waits on something no message resolves, before it changes
    anything; then the chat's waiting approval cards are cancelled, a question Atlas asked there
    gets its note, and a task that takes the message carries on (`resume_with_message`)."""
    previous = tasks.current(database, session_id)
    refuse_if_paused(previous)
    chat_approvals.cancel_waiting(desk, database, session_id)
    # Written in the chat while Atlas's question waited: it may or may not answer it.
    instead = close_forms() or (
        question_notes.instead(database, previous)
        if previous is not None
        and previous.status == "waiting"
        and previous.wait_reason == "answer"
        and previous.trigger == "chat"
        else None
    )
    carries_on = resume_with_message(database, session_id, owner=owner, now=now)
    return Intake(carries_on, instead)


def resume_answer(
    connection: TaskConnection, session_id: str, *, keep_cards: bool = False
) -> tasks.Task | None:
    """Admit fresh direction without releasing private Screen control or recovery fences.
    Waiting drafts are independent review items and survive unrelated chat direction.
    `keep_cards` remains a compatibility argument for callers refining the current work."""
    return resume_with_message(
        connection.database,
        session_id,
        owner=connection.agent.owner,
        now=connection.accounts.clock,
    )


def resume_with_message(
    database: sqlite3.Connection, session_id: str, *, owner: str, now: Callable[[], datetime]
) -> tasks.Task | None:
    """The session's task a new message carries on, claimed by `owner`: one ready with work to
    resume, or one waiting that takes a message (`refuse_if_paused` refuses the rest); None when
    the message starts a task of its own."""
    previous = tasks.current(database, session_id)
    if previous is None:
        return None
    if previous.status == "ready" and (
        checkpoints.latest(database, previous.id)[0]
        or any(not child.superseded for child in tasks.children(database, previous.id))
    ):
        return tasks.claim(database, previous.id, owner, now=now().timestamp())
    if previous.status != "waiting":
        return None
    refuse_if_paused(previous)
    at = now().timestamp()
    # New direction does not decide earlier drafts. Their exact review and task authority are
    # checked again at Send; only explicit dismissal, Stop or replacement withdraws them.
    with transaction(database):
        tasks.continue_task(database, previous.id, now=at)
        claimed = tasks.claim(database, previous.id, owner, now=at)
        if claimed is None:
            raise RpcError(RpcErrorCode.SESSION_BUSY, "This task is already continuing.")
    return claimed
