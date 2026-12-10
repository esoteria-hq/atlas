"""Asking the run's cloud computer from a tool: what the browser, terminal and file tools share."""

import asyncio
from collections.abc import Awaitable, Callable

from atlas.config import cloud_capabilities, has_cloud_computer
from atlas.integrations.cloud_computer import Asker, CloudComputer, CloudComputerError
from atlas.integrations.cloud_computer_config import resolve_cloud_computer
from atlas.store import action_reviews, cloud_secrets, task_folders, tasks
from atlas.store.vault import VaultUnavailable
from atlas.tools.moving_in import move_in_once
from atlas.tools.no_cloud_computer import NO_CLOUD_COMPUTER as NO_CLOUD_COMPUTER
from atlas.tools.no_cloud_computer import NO_WHOLE_CLOUD_COMPUTER
from atlas.tools.registry import ToolContext

STOPPED = "Atlas stopped waiting for its cloud computer: the user pressed Stop."

type Ask[T] = Callable[[CloudComputer, Asker], Awaitable[T]]


class Stopped(Exception):
    """The user pressed Stop while Atlas waited on its cloud computer."""


def saved_secrets(context: ToolContext) -> dict[str, str]:
    """The user's secrets for commands, by name, for a command's environment
    (`store.cloud_secrets`); none while the Vault can't be opened."""
    try:
        return cloud_secrets.environment(context.database)
    except VaultUnavailable:
        return {}


def computer_client(context: ToolContext) -> CloudComputer | None:
    """The run's cloud computer as the client its asks go through; None when the run has none."""
    computer = context.services.cloud_computer
    if isinstance(computer, CloudComputer):
        return computer
    if computer is None:
        return resolve_cloud_computer(None)
    return None


async def _ask[T](
    context: ToolContext, ask: Ask[T], asker_for: Callable[[ToolContext], Asker]
) -> T:
    computer = computer_client(context)
    if computer is None:
        raise CloudComputerError(NO_CLOUD_COMPUTER)
    if context.action.reviewed_card_id:
        action_reviews.check(
            context.database, context.action.reviewed_card_id, now=context.clock().timestamp()
        )
    elif context.run_state.task and not tasks.owned(
        context.database, context.run_state.task, now=context.clock().timestamp()
    ):
        raise Stopped
    if has_cloud_computer():
        limits = cloud_capabilities()
        asker = asker_for(context)
        await or_stop(
            context,
            computer.configure_storage(
                limits.project_bytes, limits.free_bytes, session_id=asker.session_id
            ),
        )
        await or_stop(
            context,
            move_in_once(context.database, computer, now=context.clock().timestamp()),
        )
    return await or_stop(context, ask(computer, asker_for(context)))


async def ask_cloud_computer[T](context: ToolContext, ask: Ask[T]) -> T:
    """`ask` of the run's cloud computer, given up on when the user presses Stop (`Stopped`). Raises
    CloudComputerError with its reason in words for the model."""
    return await _ask(context, ask, run_asker)


async def ask_whole_cloud_computer[T](context: ToolContext, ask: Ask[T]) -> T:
    """`ask_cloud_computer`, for an ask only a whole cloud computer answers (its commands,
    files, repositories, feeds and coding jobs): never sent to Atlas's Chrome, which only
    browses, but refused with CloudComputerError saying so."""
    if computer_client(context) is not None and not has_cloud_computer():
        raise CloudComputerError(NO_WHOLE_CLOUD_COMPUTER)
    return await _ask(context, ask, task_asker)


def _asker(context: ToolContext, owner: tasks.Task | None, *, browser_only: bool = False) -> Asker:
    session_id = owner.session_id if owner else context.session_id
    return Asker(
        session_id,
        context.run_state.trigger,
        owner.id if owner else None,
        owner.epoch if owner else None,
        context.decision.authority_guard,
        context.action.expected_evidence,
        task_folders.folder_of(context.database, session_id, now=context.clock()),
        browser_only=browser_only,
    )


def _own_task(context: ToolContext) -> tasks.Task | None:
    owner = context.run_state.task
    while owner is not None and owner.subagent_type == "computerUse" and owner.parent_id:
        parent = tasks.find(context.database, owner.parent_id)
        if parent is None:
            break
        owner = parent
    return owner


def run_asker(context: ToolContext) -> Asker:
    """The browser owner (`tasks.browser_owner`) and session, with its chat task folder."""
    own = _own_task(context)
    owner = (
        tasks.browser_owner(context.database, context.run_state.task)
        if context.run_state.task
        else None
    )
    borrowed = owner is not None and own is not None and owner.id != own.id
    return _asker(context, owner, browser_only=borrowed)


def task_asker(context: ToolContext) -> Asker:
    """The run's own task (or parent for computerUse), without chaining across chat messages."""
    return _asker(context, _own_task(context))


async def or_stop[T](context: ToolContext, waiting: Awaitable[T]) -> T:
    """`waiting`'s result, unless the user presses Stop first (`Stopped`, and it is cancelled)."""
    asked = asyncio.ensure_future(waiting)
    if context.run_state.stopped is None:
        return await asked
    stop = asyncio.ensure_future(context.run_state.stopped.wait())
    try:
        await asyncio.wait({asked, stop}, return_when=asyncio.FIRST_COMPLETED)
    except asyncio.CancelledError:
        asked.cancel()
        raise
    finally:
        stop.cancel()
    if not asked.done():
        asked.cancel()
        raise Stopped
    return asked.result()
